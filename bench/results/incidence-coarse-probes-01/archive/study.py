"""Acquire or recheck the frozen three-reader access comparison."""

import argparse
import json
import os
import shutil
import sys
from hashlib import file_digest, sha256
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import probes
from report import analyze, compact
from schedule import (
    ACCESS,
    HERE,
    MINI_PLAN,
    PANEL,
    PLAN,
    partners,
    population,
    read,
    require,
)

SEG = "4ccfd450416cd6efd4e2cea88ca3b6543b767cf95cb418e487071a1eea30fca8"
ORDERS = "185a915a4728143a355f4b7b4b4a2e791fb67dfe3e4c3b26c74b7a1d229ba6df"
STREAMS = "bfc41992b575ef401823a4e7c6b7734659752faa58f2cdf8f84a3cce1a121405"
EXPECTED = dict(
    PSO="fec93e51161b4925197b1fc9fb0fdc962d551c2173d9a5f443f31b0303f6d74c",
    POS="53032d0a5983df9afad60b3a86b8bd2de8a0ba64379a280f4c32418b226ce29e",
    predicates=8604,
    rows=1253567798,
    bytes=8004449712,
    image=SEG,
)
MINI = dict(
    seg="5d3a777b54e388cc54c194ba0a4df8b5a58d361a8c6d0bb015afe1cc08de34d0",
    coarse="091f8fa7be8b094e5ab68b4534631a84f9cd058631f0983db2e6c5bef590dfb3",
    streams="88d563db1c4f18360dee9546fe2144075917ddebf66b63338df4e473dd97bd64",
    seg_bytes=97296,
    coarse_bytes=63040,
    plan=MINI_PLAN,
)
LIMIT = 2 << 20
LEDGER_LIMIT = 4 << 20


def digest(raw):
    return sha256(raw).hexdigest()


def package():
    seal = (HERE / "SHA256SUMS").read_bytes()
    expected = set(
        "README.md columns.py mini.tsv panel.tsv probes.py report.py sanity.py schedule.py source.py study.py verify.sh".split()
    )
    for line in seal.decode().splitlines():
        pin, name = line.split("  ")
        require(name in expected, "manifest name")
        expected.remove(name)
        read(HERE / name, pin)
    require(not expected, "missing manifest entries")
    return digest(seal)


def admit(folder, pin):
    if pin is None:
        for name, key in [("plan.tsv", "plan"), ("streams.tsv", "streams")]:
            read(folder / name, MINI[key])
        return MINI
    proof = json.loads(read(folder / "verified.json", pin))
    pins = proof["hashes"]
    require(
        pins["orders.json"] == ORDERS and pins["streams.tsv"] == STREAMS,
        "complete digest pins",
    )
    registration = json.loads(
        read(folder / "registration.json", pins["registration.json"])
    )
    require(
        registration["plan"] == PLAN and registration["expected"] == EXPECTED,
        "wrong registration",
    )
    order = json.loads(read(folder / "orders.json", ORDERS))
    read(folder / "streams.tsv", STREAMS)
    require(
        order == proof["orders"]
        and all(order[k] == EXPECTED[k] for k in ("predicates", "rows", "PSO", "POS"))
        and order["bytes_per_order"] == 24 * EXPECTED["rows"],
        "order identity",
    )
    require(0 < proof["bytes"] <= 4 * EXPECTED["rows"], "image ceiling")
    return dict(
        seg=SEG,
        seg_bytes=EXPECTED["bytes"],
        coarse=proof["image_sha256"],
        coarse_bytes=proof["bytes"],
        streams=STREAMS,
        orders=ORDERS,
        plan=PLAN,
        panel=PANEL,
        verified=pin,
    )


def identity(fd):
    st = os.fstat(fd.fileno())
    return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns


def put(path, raw):
    require(len(raw) <= LIMIT, "artifact ceiling")
    with path.open("xb") as f:
        f.write(raw)
        f.flush()
        os.fsync(f.fileno())


def collect(rows, tiny, inputs, raw, encoded, out):
    pairs = partners(rows, tiny)
    for path in (raw, encoded):
        require(path.is_file() and not path.is_symlink(), "regular source required")
    with raw.open("rb", buffering=0) as a, encoded.open("rb", buffering=0) as b:
        handles = [a, b]
        before = [identity(f) for f in handles]
        for key, f in zip(("seg", "coarse"), handles, strict=True):
            require(identity(f)[2] == inputs[key + "_bytes"], key + " bytes")
            require(
                file_digest(f, "sha256").hexdigest() == inputs[key], key + " identity"
            )
        require(before == [identity(f) for f in handles], "changed during admission")
        with (out / "ledger.jsonl").open("xb") as ledger:
            for row in rows:
                partner = pairs.get(row["i"])
                try:
                    rec = probes.run(a.fileno(), b.fileno(), row, partner)
                except (ArithmeticError, IndexError, ValueError, OSError) as exc:
                    rec = dict(
                        i=row["i"],
                        partner=partner,
                        error=type(exc).__name__ + " " + str(exc)[:160],
                    )
                ledger.write(compact(rec))
                ledger.flush()
                require(ledger.tell() <= LEDGER_LIMIT, "ledger ceiling")
            os.fsync(ledger.fileno())
        require(before == [identity(f) for f in handles], "changed during queries")
        require(before == [identity_path(p) for p in (raw, encoded)], "replaced source")


def identity_path(path):
    with path.open("rb", buffering=0) as f:
        return identity(f)


def reduce_ledger(rows, tiny, raw):
    ledger = [json.loads(line) for line in raw.splitlines()]
    require(len(ledger) == len(rows), "incomplete ledger")
    require(raw == b"".join(map(compact, ledger)), "ledger format")
    return analyze(rows, ledger, tiny)


def receipt(reg, ledger, status, tables):
    return compact(
        dict(
            registration=digest(compact(reg)),
            inputs=reg["inputs"],
            kit=reg["kit"],
            access=reg["access"],
            tiny=reg["tiny"],
            status=status,
            hashes={k: digest(v) for k, v in tables.items()}
            | {"ledger.jsonl": digest(ledger)},
        )
    )


def acquire(args):
    tiny = args.command == "tiny"
    inputs = admit(args.folder, None if tiny else args.pin)
    rows = population(tiny)
    reg = dict(kit=package(), access=ACCESS, tiny=tiny, inputs=inputs)
    raw = args.folder / "input.seg" if tiny else args.seg
    encoded = args.folder / ("mini.coarse" if tiny else "image.coarse")
    out = args.out
    require(
        not out.resolve().is_relative_to(args.folder.resolve()),
        "keep input folder immutable",
    )
    out.mkdir()
    require(shutil.disk_usage(out).free >= 16 << 20, "need 16 MiB free disk")
    put(out / "registration.json", compact(reg))
    collect(rows, tiny, inputs, raw, encoded, out)
    ledger = (out / "ledger.jsonl").read_bytes()
    status, tables = reduce_ledger(rows, tiny, ledger)
    for name, data in tables.items():
        put(out / name, data)
    sealed = receipt(reg, ledger, status, tables)
    put(out / "receipt.json", sealed)
    return status, digest(sealed)


def audit(args):
    out = args.out
    actual = read(out / "receipt.json", args.pin)
    proof = json.loads(actual)
    reg = json.loads(read(out / "registration.json", proof["registration"]))
    require(reg["kit"] == package() and reg["access"] == ACCESS, "code changed")
    tiny = reg["tiny"]
    inputs = reg["inputs"]
    if tiny:
        require(inputs == MINI, "fixture provenance")
    else:
        require(
            inputs["seg"] == SEG
            and inputs["seg_bytes"] == EXPECTED["bytes"]
            and inputs["streams"] == STREAMS
            and inputs["orders"] == ORDERS
            and inputs["plan"] == PLAN
            and inputs["panel"] == PANEL
            and 0 < inputs["coarse_bytes"] <= 4 * EXPECTED["rows"],
            "real provenance",
        )
    ledger = read(out / "ledger.jsonl", proof["hashes"]["ledger.jsonl"], LEDGER_LIMIT)
    status, tables = reduce_ledger(population(tiny), tiny, ledger)
    for name, expected in tables.items():
        require(read(out / name, proof["hashes"][name]) == expected, "report changed")
    require(actual == receipt(reg, ledger, status, tables), "inconsistent receipt")
    return status, args.pin


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    live = commands.add_parser("run")
    live.add_argument("seg", type=Path)
    live.add_argument("folder", type=Path)
    live.add_argument("pin", help="external SHA-256 of verified.json")
    live.add_argument("out", type=Path)
    fixture = commands.add_parser("tiny")
    fixture.add_argument("folder", type=Path)
    fixture.add_argument("out", type=Path)
    replay = commands.add_parser("audit")
    replay.add_argument("out", type=Path)
    replay.add_argument("pin", help="external SHA-256 of receipt.json")
    args = parser.parse_args()
    status, pin = audit(args) if args.command == "audit" else acquire(args)
    print(
        json.dumps(
            dict(receipt=pin, passed=status["passed"], counts=status["counts"]),
            sort_keys=True,
        )
    )
    return 0 if status["passed"] else 2


if __name__ == "__main__":
    sys.exit(main())
