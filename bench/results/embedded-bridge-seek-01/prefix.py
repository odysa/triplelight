import csv
import statistics
import sys
from importlib import import_module

sys.path.insert(0, sys.argv[1])

check = import_module("check")
data = list(csv.DictReader(check.text("compare.tsv").splitlines(), delimiter="\t"))
walks = []
for line in check.text("iodecode-pilot-1024.err").splitlines():
    if line.startswith("guard_io "):
        walks.append(line)
    if line.startswith("decode "):
        key = line.split()[1]
        if len(walks) == 6:
            x, y = [
                check.deltas(walks[i : i + 2], [p])
                for i, p in [(0, "existing"), (2, "probe")]
            ]
            med = [
                statistics.median(
                    int(r["ns"])
                    for r in data
                    if r["key"] == key and r["mode"] == "decode-" + m + "-1024"
                )
                for m in ["control", "hybrid"]
            ]
            print(
                key,
                x[0] + x[2],
                y[0] + y[2],
                sum(x[3:]),
                sum(y[3:]),
                "best",
                "probe" if med[0] > med[1] else "existing",
            )
        walks = []
