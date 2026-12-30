"""Reconstruct pre-experiment invariants from small published receipts only."""
import csv
import hashlib
import io
import json
import sys
from pathlib import Path


PINS = {
    "incidence-six-01/README.md": "c16f8bee24dbad07010f4ca6d7fc0d6d8944c02dbfbb066515fb69bb4e2aafd8",
    "incidence-six-01/METHODS.md": "1c87afc45c8004fd1e3f40e9c0443bc010904c68c32449709c27e28ce022279d",
    "incidence-six-01/data/streams.csv": "4e644ce2cf4f34ba87ed9e923ae0c52d714b48d4f56c88068463b061d46068dd",
    "incidence-six-01/data/reader.csv": "48d08f2c90fabd538c2eb107da449c8e99968fa19cc027414c8ff955cc051b23",
    "incidence-six-01/data/resources.csv": "3a6c8108301be77f448beda03f5408d025ed811a8ba3d729be239adb1fe034ba",
    "incidence-coarse-01/evidence/orders.json": "185a915a4728143a355f4b7b4b4a2e791fb67dfe3e4c3b26c74b7a1d229ba6df",
    "incidence-coarse-01/evidence/verified.json": "279bbc2e6f1fcf223665582d4a007eb7059ea2343b909ff2562e9d7096e3ba0d",
    "incidence-coarse-source-01/core/native/axes.rs": "0509db974c5ebb06578973c39f3d03844f74e6cc1842f7a7e8e6b89a25c3695f",
}


def check(holds, reason):
    if not holds:
        raise ValueError(reason)


def audit(root):
    files = {}
    for key, digest in PINS.items():
        path = root/key
        check(path.stat().st_size < (1 << 18), key)
        data = path.read_bytes()
        check(hashlib.sha256(data).hexdigest() == digest, key)
        files[key] = data.decode("utf-8")
    coarse = json.loads(files["incidence-coarse-01/evidence/verified.json"])
    orders = json.loads(files["incidence-coarse-01/evidence/orders.json"])
    check(coarse["orders"] == orders, "Coarse order commitment")
    n = orders["rows"]
    check(orders["bytes_per_order"] == 24*n, "triple size")
    seg = "4ccfd450416cd6efd4e2cea88ca3b6543b767cf95cb418e487071a1eea30fca8"
    size = 8_004_449_712
    check(seg in files["incidence-six-01/METHODS.md"] and
          f"{size:,}-byte" in files["incidence-six-01/README.md"], "SEG commitment")

    def table(name):
        return list(csv.DictReader(io.StringIO(files["incidence-six-01/data/"+name+".csv"])))

    streams = {r["order"]: r for r in table("streams")}
    check(set(streams) == {"PSO", "POS", "SPO", "SOP", "OPS", "OSP"}, "orders")
    for order, result in streams.items():
        check(int(result["rows"]) == n and int(result["checked_bytes"]) == 24*n, order)
        if order in ("PSO", "POS"):
            check(result["sha256"] == orders[order], order)

    readers = {r["order"]: r for r in table("reader")}
    tails = {r["order"]: r for r in table("resources") if r["role"] == "transform"}

    def pushes(order):
        return int(readers[order]["queue_pushes"])+int(readers[order]["bypass"])

    totals = {}
    for side, first, last in (("s", "SPO", "SOP"), ("o", "OPS", "OSP")):
        keys = int(tails["SOP" if side == "s" else "OPS"]["group_count"])
        pairs = pushes(first)
        shared = int(readers[last]["shared_tail_rows"])
        check(pushes(last)-pairs == shared, side)
        check(0 < keys <= pairs <= n and 0 <= shared <= n, side)
        totals[side] = {"keys": keys, "pairs": pairs, "shared_triples": shared,
                        "individual_wire_bytes": pairs*16}
    return {"seg_sha256": seg, "seg_bytes": size, "coarse_bytes": coarse["bytes"],
            "coarse_sha256": coarse["image_sha256"], "orders": orders, "roles": totals,
            "union_plus_shared_pairs": totals["s"]["pairs"]+totals["o"]["pairs"]}


if __name__ == "__main__":
    check(len(sys.argv) == 2, "supply the published bench/results path")
    print(json.dumps(audit(Path(sys.argv[1])), sort_keys=True, indent=2))
