"""Check the published frame ledger and restore the two historical hash lists."""

import csv
import hashlib
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ledger

HERE = Path(__file__).resolve().parent

EVIDENCE = HERE / "evidence"
SEAL = "c21ca1747a3edb581e654480ace844223ff9d34a0fc93ad1fe6f2d1fe28cc988"
HELD = "0f14be5e3e7e94631001e8e9541b30a5f78f50f0ad4ca1bac47c50e98ecc3d0e"
# incidence-billion-01/pins.json, whole. The numeric stream digests were
# recorded before this experiment and compared bytewise there.
SOURCE = {
    "image": "4ccfd450416cd6efd4e2cea88ca3b6543b767cf95cb418e487071a1eea30fca8",
    "bytes": 8_004_449_712,
    "rows": 1_253_567_798,
    "predicates": 8_604,
    "PSO": "fec93e51161b4925197b1fc9fb0fdc962d551c2173d9a5f443f31b0303f6d74c",
    "POS": "53032d0a5983df9afad60b3a86b8bd2de8a0ba64379a280f4c32418b226ce29e",
}
SIZE = 5_710_156_120
MAX = 300_000_000
LIMIT = 7168
ORDERS = ("PSO", "POS")


def sha(path):
    with path.open("rb") as src:
        return hashlib.file_digest(src, "sha256").hexdigest()


def load(path):
    return json.loads(path.read_text())


def unpack_hashes(rows, path):
    packets = hashlib.sha256(b"predicate\tpacket_sha256\n")
    streams = hashlib.sha256(b"i\tp\tn\tPSO\tPOS\n")
    with path.open() as f:
        hashes = csv.reader(f, delimiter="\t")
        assert next(hashes) == ["i", "packet_sha256", *ORDERS]
        for row, (index, packet, pso, pos) in zip(rows, hashes, strict=True):
            assert str(row["i"]) == index
            assert (packet == "-") == (row["decision"] != "adopt")
            for value in (pso, pos, *([packet] if packet != "-" else [])):
                assert re.fullmatch("[0-9a-f]{64}", value)
            p, n = row["p"], row["n"]
            packets.update(f"{p}\t{packet}\n".encode())
            streams.update(f"{index}\t{p}\t{n}\t{pso}\t{pos}\n".encode())
    return packets.hexdigest(), streams.hexdigest()


def check(evidence=EVIDENCE):
    seal = evidence / "commitment.sha256"
    assert sha(seal) == SEAL
    for line in seal.read_text().splitlines():
        digest, file = line.split("  ")
        assert sha(evidence / file) == digest, file
    encoded = load(evidence / "encoded.json")
    verified = load(evidence / "audit/verified.json")
    assert verified["input_seal"] == sha(evidence / "encoded.json")
    assert encoded["image.held"] == verified["archive"] == HELD
    for f in ("registration.json", "frames.tsv", "storage.json"):
        assert sha(evidence / f) == encoded[f], f
    hashes = verified["hashes"]
    assert sha(evidence / "audit/orders.json") == hashes["orders.json"]
    assert hashes["emit.err"] == encoded["encode.err"] == hashlib.sha256().hexdigest()
    spec = load(evidence / "registration.json")
    assert spec["expected"] == SOURCE
    assert spec["mib"] == LIMIT and spec["max_rows"] == MAX
    rows = ledger.parse(evidence / "frames.tsv", MAX, LIMIT)
    assert len(rows) == SOURCE["predicates"]
    assert sum(r["n"] for r in rows) == SOURCE["rows"]
    assert sum(r["g"] for r in rows) == 369_686_747
    adopted = [r for r in rows if r["decision"] == "adopt"]
    assert sum(r["edge_levels"] for r in adopted) == 13_481_151_950
    assert max(r["depth"] for r in adopted) == 14
    summary = ledger.report(rows, SOURCE["bytes"], SIZE)
    assert load(evidence / "storage.json") == summary
    packets, streams = unpack_hashes(rows, evidence / "digests.tsv")
    assert encoded["packets.tsv"] == packets
    assert hashes["streams.tsv"] == streams
    assert verified["orders"] == {k: SOURCE[k] for k in ORDERS}
    assert load(evidence / "audit/orders.json") == {
        "predicates": len(rows),
        "rows": SOURCE["rows"],
        "bytes_per_order": 24 * SOURCE["rows"],
        **verified["orders"],
    }
    return {
        **{
            f: encoded[f]
            for f in ("frames.tsv", "packets.tsv", "storage.json", "image.held")
        },
        **{f: hashes[f] for f in ("streams.tsv", "orders.json")},
    }


if __name__ == "__main__":
    if len(sys.argv) != 1:
        sys.exit("usage: audit.py")
    check()
    print(
        f"Verified ledger and historical digests, {SOURCE['predicates']} frames, "
        f"{SOURCE['rows']} rows, {SOURCE['bytes']} -> {SIZE} bytes."
    )
