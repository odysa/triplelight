"""Pinned release receipt verification. No process launch or source lookup."""
from gzip import GzipFile
from io import BytesIO
import json
from pathlib import Path
import re

from .evidence import _ROOT, _archive, _check_cuts, _digest, _pins
from .projection import check
from .verify import FILES, decode, exact, validate
from .workloads import requests

_TEST = "path::crj::tests::composite_oracle::capture_composite_oracle"
_DEFERRED_DRIVER = "62d78282ac15971090b0b07c9aa4c3e52bcdcf1d4bbcfd21741b92c885390a6b"
_PACKED_DRIVER = "38e3cf2e17f4df7b3a79fe50e1e0d841c8919f4e5b5ee9808e91e3ff6c6f9ec1"
_STREAM_LIMIT = 1 << 20
_GAUGES = ("peak_bytes", "watermark_bytes", "union_bytes")


def canonical(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode()


def _hex(value, length):
    return (type(value) is str and len(value) == length and
            re.fullmatch("[0-9a-f]+", value) and int(value, 16) != 0)


def _keys(obj, keys):
    check(type(obj) is dict and obj.keys() == set(keys.split()), "unexpected fields")


def build_identity(build, revision, expected_build):
    """The expected build digest must come from an independent, reviewed source."""
    _keys(build, "commit tree binary_sha256 lock_sha256 driver_sha256 "
                 "rustc_commit toolchain target profile test")
    check(_hex(revision, 40) and revision == build["commit"], "source revision")
    for k in ("tree", "rustc_commit"):
        check(_hex(build[k], 40), "tree or compiler commit")
    for k in ("binary_sha256", "lock_sha256", "driver_sha256"):
        check(_hex(build[k], 64), "build digest")
    proof = _pins()["provenance"]
    drivers = {_DEFERRED_DRIVER, _PACKED_DRIVER, proof["capture_input_sha256"]["composite_oracle.rs"],
               proof["later_snapshot_sha256"]["crj/tests/composite_oracle.rs"]}
    check(build["driver_sha256"] in drivers, "unreviewed test harness")
    check(build["profile"] == "release" and build["test"] == _TEST, "profile or test")
    check(build["toolchain"] == "1.100.0", "toolchain")
    check(type(build["target"]) is str and
          re.fullmatch(r"[a-z0-9_]+(?:-[a-z0-9_]+){2,4}", build["target"]), "target")
    check(_digest(canonical(build)) == expected_build, "untrusted build")


def _read(path, cap):
    check(not path.is_symlink() and path.is_file(), "missing or linked file")
    with path.open("rb") as stream:
        data = stream.read(cap + 1)
    check(0 < len(data) <= cap, "invalid length")
    return data


def _historical(key, pins):
    name = ("release." if key == "meters" else "") + key + ".jsonl.gz"
    return _archive((_ROOT / "raw" / name).read_bytes(), pins["archives"][name])


def _verify_streams(raw):
    """Reject omissions, wire changes, reordered jobs and unexpected meter keys."""
    pins = _pins()
    registry = pins["provenance"]["capture_input_sha256"]["workloads.py"]
    check(_digest((_ROOT / "workloads.py").read_bytes()) == registry, "changed registry")
    jobs = tuple(requests())
    check(len(jobs) == len({j.key for j in jobs}) == 432, "registry")
    check(len({j.graph.name for j in jobs}) == 18, "graph inventory")
    check(set(raw) == set(FILES), "missing or extra stream")
    for key in FILES:
        check(len(raw[key]) <= _STREAM_LIMIT, "oversize stream")
        check(raw[key].endswith(b"\n") and raw[key].count(b"\n") == 432,
              "expected 432 terminated records in " + key)
    answer = validate({k: BytesIO(v) for k, v in raw.items()}, jobs)
    if answer["status"] != "consistent":
        first = answer["failures"][0].get("record", 433)
        check(False, f"first invalid record {first}, {len(answer['failures'])} invalid")
    hashes = answer.pop("sha256")
    check(exact(answer, pins["reference"]), "different weighted result")
    for key in ("trace", "answers"):
        check(hashes[key] == pins["profiles"]["release"]["streams"][key],
              "changed " + key + " bytes")
    deltas = dict.fromkeys(_GAUGES, 0)
    reference_meters = _historical("meters", pins)
    for old, new in zip(reference_meters.splitlines(),
                        raw["meters"].splitlines(), strict=True):
        a, b = decode(old), decode(new)
        check(a.keys() == b.keys(), "changed meter schema")
        for k in a:
            if k in _GAUGES:
                deltas[k] += int(a[k] != b[k])
            elif k not in ("scheduler_ns", "probe_ns"):
                check(exact(a[k], b[k]), "changed stable meter")
    # Reuse the registered cut check only after all new logical meter fields
    # match. Its historical peak-gauge symmetry need not hold on the new host.
    cuts = _check_cuts(jobs, reference_meters)
    return hashes, {"records": 432, "counts": answer["counts"],
                    "groups": answer["groups"], "gauge_changes": deltas,
                    "checked_cuts": cuts["positions"], "incompatible": cuts["incompatible"]}


def verify(directory, revision, build_pin, receipt_pin):
    """Read only the independently pinned release and the shared fixture bytes."""
    location = Path(directory)
    check({p.name for p in location.iterdir()} == {"receipt.json", "meters.jsonl.gz"},
          "release directory inventory")
    encoded = _read(location / "receipt.json", 16 << 10)
    check(_digest(encoded) == receipt_pin, "untrusted receipt")
    receipt = decode(encoded)
    _keys(receipt, "version build streams gzip_sha256")
    check(exact(receipt["version"], 1), "schema")
    build_identity(receipt["build"], revision, build_pin)
    blob = _read(location / "meters.jsonl.gz", _STREAM_LIMIT)
    check(_digest(blob) == receipt["gzip_sha256"], "meter archive digest")
    with GzipFile(fileobj=BytesIO(blob)) as stream:
        meters = stream.read(_STREAM_LIMIT + 1)
    pins = _pins()
    raw = {k: _historical(k, pins) for k in ("trace", "answers")}
    raw["meters"] = meters
    hashes, summary = _verify_streams(raw)
    check(exact(hashes, receipt["streams"]), "raw stream digest")
    return {"status": "matched-pinned-receipt", "commit": revision,
            "binary_sha256": receipt["build"]["binary_sha256"], **summary}
