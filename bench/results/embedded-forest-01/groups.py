"""Create a separate grouped workload on all timed-out single-center shapes."""

import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(sys.argv[2]) / "embedded-full-order-01/products"))
from classify import components

with (
    Path(sys.argv[2]) / "embedded-optional-leaf-01/integrated/integrated.tsv"
).open() as f:
    keys = {
        r["key"]
        for r in csv.DictReader(f, delimiter="\t")
        if r["mode"] == "grow" and r["state"] == "timeout"
    }
for row in Path(sys.argv[1]).read_text().splitlines():
    k, q = row.split("\t", 1)
    if k not in keys:
        continue
    triples, _ = components(q)
    centers = set.intersection(
        *[{v for v in (a, b) if v.startswith("?")} for a, _, b in triples]
    )
    if centers:
        c = min(centers)
        print(
            k,
            q.replace("SELECT *", f"SELECT {c} (COUNT(*) AS ?n)") + " GROUP BY " + c,
            sep="\t",
        )
