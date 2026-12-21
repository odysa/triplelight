"""A single positive pair can save arbitrarily many records through literal minima."""

from pathlib import Path
import json
import sys

from .role_costs import require
from .role_prices import digest
from .role_reuse import compare, execute
from .role_support import parse, run
from .role_support_family import write


def fixture(k):
    require(k >= 2, "need at least two decoys")
    s, t, d, w = 0, 1, 2, 3
    z = 4 + 2*k
    rows = [(s, 0, z), (z, 0, t)]
    for i in range(k):
        a, b, marker = 4 + i, 4 + k + i, z + 1 + i
        rows.extend([(s, 0, a), (a, 0, d), (w, 0, b), (b, 0, t),
                     (marker, 1, a), (b, 1, marker)])
    packet = dict(schema="ordered-positive-product-v1", rows=len(rows), predicate=0,
                  predicate_edges=4*k+2, outer="left", left=[[s, 1]], right=[[t, 1]],
                  distance=[[2]], pairs=1, positive=1)
    return sorted(rows), packet


def freeze(before, after, out, k=128):
    out.mkdir()
    rows, q = fixture(k)
    path = out / "rows.bin"
    write(rows, path)
    tables = {}
    for arm in ("role", "joint"):
        ref = parse(run(before, path, arm == "joint", q))
        prices = compare(execute(after, path, arm, q), ref, arm == "joint")
        for (mode, policy), row in prices.items():
            require(row["mass"] == 1, "witness missing")
            if policy == "Meeting":
                require(row["forward"] == row["reverse"] == k+1
                        and row["meetings"] == 1, "incorrect meeting depth")
                if mode != "Raw" and arm == "role":
                    records = 22 if mode in ("Marks", "Stream") else 18
                    require(row["minimum"] == row["raw"] == row["joint"] == row["epoch"] == records
                            and row["baseline"] == row["leader"] == records + 2*(k+1),
                            "incorrect meeting price")
        tables[arm] = [dict(projection=m, policy=p, **prices[m, p]) for m, p in sorted(prices)]
    for name, data in (("packet.json", q), ("prices.json", tables)):
        (out / name).write_text(json.dumps(data, sort_keys=True, indent=2) + "\n")
    return {p.name: digest(p.read_bytes()) for p in sorted(out.iterdir())}


if __name__ == "__main__":
    print(json.dumps(freeze(*map(Path, sys.argv[1:])), sort_keys=True, indent=2))
