"""Independent frame accounting and streaming reference checker for coarse images."""

import csv
import hashlib
import json
import os
import resource
import struct
import subprocess
import sys
from collections import Counter
from pathlib import Path

if not __debug__:
    raise RuntimeError("assertions required")

HERE = Path(__file__).resolve().parent
MIB = 1 << 20
RESERVE = 192 * MIB
LIMIT = 2560 * MIB
AS_LIMIT = 3072 * MIB
META = "i p n g source axes hot mode b R hist_max anchors residual frame_max".split()
ACTUAL = (
    "i p n mode b R hist_bits hist_bytes walk samples main tail actual charged".split()
)
IMAGE = "4ccfd450416cd6efd4e2cea88ca3b6543b767cf95cb418e487071a1eea30fca8"
PLAN = "6b7669d42c2f97346da8ce2ecd28d58607281172a9cfe72a0f91762b57e26702"
STREAMS = "bfc41992b575ef401823a4e7c6b7734659752faa58f2cdf8f84a3cce1a121405"
ORDERS = "185a915a4728143a355f4b7b4b4a2e791fb67dfe3e4c3b26c74b7a1d229ba6df"
EXPECTED = dict(
    PSO="fec93e51161b4925197b1fc9fb0fdc962d551c2173d9a5f443f31b0303f6d74c",
    POS="53032d0a5983df9afad60b3a86b8bd2de8a0ba64379a280f4c32418b226ce29e",
    predicates=8604,
    rows=1253567798,
    bytes=8004449712,
    image=IMAGE,
)


def sha(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def pin(path, digest, maximum=2 * MIB):
    assert path.is_file() and path.stat().st_size <= maximum and sha(path) == digest, (
        path
    )
    return path


def save(path, data):
    with path.open("x") as file:
        file.write(json.dumps(data, indent=2, sort_keys=True) + "\n")
        file.flush()
        os.fsync(file.fileno())


def table(path, fields):
    assert path.stat().st_size <= 2 * MIB
    with path.open() as src:
        reader = csv.DictReader(src, delimiter="\t")
        assert reader.fieldnames == fields
        return [
            {k: v if k == "mode" else int(v) for k, v in row.items()} for row in reader
        ]


def reference(public):
    d = public / "evidence"
    plan = table(pin(HERE / "plan.tsv", PLAN), META)
    reg = pin(
        d / "registration.json",
        "c67ce15b4370123b44163f41760f5cac851e02a2d1f18a4f36c61cde65c79b04",
    )
    assert json.loads(reg.read_text())["expected"] == EXPECTED
    pin(d / "audit/orders.json", ORDERS)
    f = pin(
        d / "frames.tsv",
        "52cf29fabaceb4ab5ab8af5aa69041796a2d10f90f96cbc09a497e96814e11ef",
    )
    h = pin(
        d / "digests.tsv",
        "7a1c0ea8c10887633bd98088615a0b2bbd58df987bb9e01ab23838635a6c1166",
    )
    with f.open() as src, h.open() as dig:
        truth = list(csv.DictReader(dig, delimiter="\t"))
        for row, s, t in zip(
            plan, csv.DictReader(src, delimiter="\t"), truth, strict=True
        ):
            for k in ("i", "p", "n", "g", "hot"):
                assert row[k] == int(s[k])
            assert row["i"] == int(t["i"])
            assert row["axes"] == int(s["axes"]) and row["source"] == int(s["original"])
            assert (
                max(row["source"], row["frame_max"] + 4 * (row["n"] + row["g"]))
                + RESERVE
                <= LIMIT
            )
    assert (
        len(plan) == EXPECTED["predicates"]
        and sum(r["n"] for r in plan) == EXPECTED["rows"]
    )
    assert (
        32 * (1 + len(plan)) + sum(r["frame_max"] for r in plan) == 4 * EXPECTED["rows"]
    )
    return plan, truth


def packed(bits):
    return 8 * ((bits + 63) // 64)


def inventory(ledger, plan, image):
    records = table(ledger, ACTUAL)
    total = sum(r["n"] for r in plan)
    base = image.stat().st_size - 32 * (len(plan) + 1)
    at = 0
    breakdown = Counter(directory=32 * (len(plan) + 1))
    modes = {m: Counter() for m in "FHI"}
    peak_pack = peak_read = 0
    with image.open("rb") as src:
        src.seek(base)
        directory = [struct.unpack("<4Q", src.read(32)) for _ in plan]
        assert struct.unpack("<8s3Q", src.read(32)) == (
            b"TLCRS001",
            len(plan),
            total,
            base,
        )
        assert src.read(1) == b""
        for i, (p, t, record) in enumerate(zip(plan, records, directory, strict=True)):
            assert (
                all(p[k] == t[k] for k in ("i", "p", "n", "mode", "b", "R"))
                and i == t["i"]
            )
            assert record == (p["p"], p["n"], at, t["actual"])
            src.seek(at)
            n, g, b, r, mode = p["n"], p["g"], p["b"], p["R"], p["mode"]
            assert mode in ("F", "H", "I")
            assert struct.unpack("<8s5Q8s", src.read(56)) == (
                b"TLRECT02",
                1,
                n,
                p["p"],
                n,
                g,
                b"COARSE01",
            )
            tag, role, bits, stride, x, y, z, h = struct.unpack("<8s7Q", src.read(64))
            assert (tag, role, bits, stride, h) == (
                b"TLBLK001",
                ord(mode),
                b,
                r,
                t["hist_bits"],
            )
            assert x <= y <= z and all(k < g or k == 2**64 - 1 for k in (x, y, z))
            assert 9 <= b <= 19 and 64 <= r <= 4096 and r & (r - 1) == 0
            q = 1 + ((n - 1) >> b)
            assert 1 <= q <= 1024 and (q == 1) == (h == 0)
            groups = (g - 1) // r
            samples = packed(
                {"F": 0, "H": 32 * (q - 1), "I": (b + 1) * groups * q}[mode]
            )
            main = packed(n * {"F": (g - 1).bit_length(), "H": 2, "I": b}[mode])
            tail = packed((n - p["hot"]) * (g - 4).bit_length()) if mode == "H" else 0
            assert t["walk"] == 8 * groups and t["samples"] == samples
            assert t["main"] == main and t["tail"] == tail
            assert t["hist_bytes"] == packed(h) <= p["hist_max"]
            assert p["anchors"] == t["walk"] + samples and p["residual"] == main + tail
            parts = {k: t[k] for k in ("walk", "samples", "hist_bytes", "main", "tail")}
            parts.update(axes=p["axes"], prior_fixed=128, descriptor=64)
            assert sum(parts.values()) == t["actual"] <= p["frame_max"]
            assert t["actual"] - packed(h) == p["frame_max"] - p["hist_max"]
            assert t["charged"] == p["source"] + RESERVE
            peak_pack = max(peak_pack, t["charged"])
            peak_read = max(peak_read, t["actual"] + 4 * (n + g) + RESERVE)
            modes[mode].update(frames=1, triples=n, bytes=t["actual"])
            breakdown.update(parts)
            at += t["actual"]
    assert at == base and sum(breakdown.values()) == image.stat().st_size
    assert max(peak_pack, peak_read) <= LIMIT
    return dict(
        bytes=sum(breakdown.values()),
        components=breakdown,
        modes=modes,
        charge_pack=peak_pack,
        charge_audit=peak_read,
        triples=total,
        frames=len(plan),
    )


def limits():
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    if sys.platform.startswith("linux"):
        resource.setrlimit(resource.RLIMIT_AS, (AS_LIMIT, AS_LIMIT))


def native(args, out, name, consume=None):
    error = out / (name + ".err")
    with error.open("xb") as err:
        sink = subprocess.PIPE if consume else (out / (name + ".tsv")).open("xb")
        try:
            with subprocess.Popen(
                args,
                stdin=subprocess.DEVNULL,
                stdout=sink,
                stderr=err,
                preexec_fn=limits,
            ) as child:
                try:
                    result = consume(child.stdout) if consume else None
                except BaseException:
                    child.kill()
                    raise
                assert child.wait() == 0, f"{name} failed, inspect {error}"
        finally:
            if consume is None:
                sink.close()
    assert error.stat().st_size == 0, error
    return result


def collect(pipe, folder, plan, truth):
    digests = {k: hashlib.sha256() for k in ("PSO", "POS")}
    buf = memoryview(bytearray(2 * MIB))
    count = 0
    with (folder / "streams.tsv").open("x") as ledger:
        ledger.write("i\tp\tn\tPSO\tPOS\n")
        for i, (row, proof) in enumerate(zip(plan, truth, strict=True)):
            n, p = row["n"], row["p"]
            hashes = {}
            for role, order in ((1, "POS"), (0, "PSO")):
                assert pipe.read(24) == struct.pack("<3Q", p, n, role), (
                    i,
                    order,
                    "framing",
                )
                remaining = 24 * n
                current = hashlib.sha256()
                while remaining:
                    got = pipe.readinto(buf[: min(len(buf), remaining)])
                    assert got, (i, order, "short body", remaining)
                    current.update(buf[:got])
                    digests[order].update(buf[:got])
                    remaining -= got
                hashes[order] = current.hexdigest()
            count += n
            ledger.write(f"{i}\t{p}\t{n}\t{hashes['PSO']}\t{hashes['POS']}\n")
            if n >= 1 << 20 or i % 256 == 0:
                ledger.flush()
            for order, got in hashes.items():
                assert got == proof[order], (i, order, got, proof[order])
        assert not pipe.read(1), "trailing triples"
    return dict(
        predicates=len(plan),
        rows=count,
        bytes_per_order=count * 24,
        **{order: h.hexdigest() for order, h in digests.items()},
    )


def peak():
    def rss(who):
        return resource.getrusage(who).ru_maxrss * (
            1 if sys.platform == "darwin" else 1024
        )

    parent = rss(resource.RUSAGE_SELF)
    child = rss(resource.RUSAGE_CHILDREN)
    assert parent + child <= 3584 * MIB, (parent, child)
    return dict(
        parent=parent,
        max_child=child,
        combined_upper=parent + child,
        child_as_limit=AS_LIMIT if sys.platform.startswith("linux") else None,
    )
