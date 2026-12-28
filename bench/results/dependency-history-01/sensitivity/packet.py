"""Read and validate just the public spelling packet used by the sensitivity checks."""
import csv
import gzip
from hashlib import sha256
from io import BytesIO, StringIO
import json
from pathlib import Path

# Counts and digests refer to uncompressed bytes.
_PINS = {
    "calls.tsv.gz": (4188235, "997e3cfe6be53a131895fbeacd9bd41b9c06df95c39ae61144cb03d8ad1df268"),
    "analysis.json.gz": (2737818, "60df13e95db66ee9d30e7a9faaee1160842ea441d96373fa8f441f9d2aa2c5fe"),
    "sessions.tsv": (8136, "b4fa02441c356052ee93bef5b3b2a5c3840817a7a503e9730616c592070da211"),
    "checks.tsv.gz": (2099146, "c716eecc8f1228d78f4840f70ea85f3d125cfe937bacf2e0c947b2c3077bf339"),
    "diagnostics.tsv": (156026, "975f4dd5bc9df64e62179e33851e382e443a827e40f95b7af9897cd64b61246e"),
}


def _raw(folder, name):
    size, digest = _PINS[name]
    opener = gzip.open if name.endswith(".gz") else open
    with opener(folder / name, "rb") as f:
        body = f.read(size + 1)
    if len(body) != size or sha256(body).hexdigest() != digest:
        raise ValueError(f"Spelling packet mismatch in {name}")
    return body


def _rows(folder, name):
    return csv.DictReader(StringIO(_raw(folder, name).decode("ascii")), delimiter="\t")


def _schedule():
    labels = "NFRHBPMS"
    for b, shift in enumerate((0, 1, 2, 3, 7, 6, 5, 4)):
        order = [labels[(labels.index(x) + shift) % 8] for x in "NFSRMHPB"]
        for api in (("ids", "http") if b % 2 == 0 else ("http", "ids")):
            for pos, arm in enumerate(order if api == "ids" else reversed(order)):
                yield b, api, pos, arm


def _queries(keys, block):
    def rank(key):
        salt = min(block, 7 - block)
        return sha256(f"order-twin-184|{salt}|{key}".encode("ascii")).digest()
    return sorted(keys, key=rank, reverse=block >= 4)


def _diagnostics(folder):
    result = {}
    for row in _rows(folder, "diagnostics.tsv"):
        key = row["arm"], row["query"]
        assert key not in result
        result[key] = tuple(int(row[col]) for col in ("events", "seeks", "edges", "rounds", "peak_bytes"))
    keys = {q for a, q in result}
    assert len(keys) == 474 and set(result) == {(x, k) for x in "FRHBPMS" for k in keys}
    return result, keys


def _samples(folder, name, header):
    rows = BytesIO(_raw(folder, name))
    assert next(rows).decode().split() == header.split()
    return rows


def load(folder: Path):
    """Return verified session metadata, call clocks, request order and untimed diagnostics."""
    if not __debug__:
        raise ValueError("Run with assertions enabled")
    grade = json.loads(_raw(folder, "analysis.json.gz"))
    diagnostics, keys = _diagnostics(folder)
    calls = _samples(folder, "calls.tsv.gz", "api block arm pass case ns")
    checks = _samples(folder, "checks.tsv.gz", "session pass ordinal status rows drop_ns")
    assignments = _rows(folder, "sessions.tsv")
    orders = [_queries(keys, b) for b in range(8)]
    assert all(orders[b] == orders[7-b][::-1] for b in range(4))
    sessions = zip(_schedule(), assignments, grade["sessions"], strict=True)
    data, streams = {}, {}
    for s, ((b, api, pos, arm), row, item) in enumerate(sessions):
        assert [row[k] for k in ("block", "api", "position", "arm")] == [str(b), api, str(pos), arm]
        assert (int(row["session"]), row["exit"], row["assigned"]) == (s, "0", "948")
        assert (item["api"], item["block"], item["position"], item["arm"]) == (api, b, pos, arm)
        for p in (0, 1):
            key = api, b, arm, p
            streams[key] = orders[b]
            for j, case in enumerate(orders[b]):
                a, block, policy, repeat, q, ns = next(calls).decode("ascii").split()
                index, visit, at, status, rows, drop = next(checks).split()
                assert (int(index), int(visit), int(at), status) == (s, p, j, b"ok")
                assert min(int(rows), int(drop)) >= 0 and (api != "http" or int(drop) == 0)
                assert (a, int(block), policy, int(repeat), q) == (*key, case)
                assert (*key, case) not in data and int(ns) > 0
                data[*key, case] = int(ns)
    assert len(data) == grade["n"] == 121344 and len(streams) == 256
    assert next(calls, None) is None and next(checks, None) is None
    return grade, data, streams, diagnostics
