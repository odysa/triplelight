"""Extract the two fixed workloads from a local copy of the complete original input."""

import csv
from pathlib import Path

prior = Path(__file__).resolve().parent.parent / "embedded-band-full-01/full.tsv"
with prior.open() as f:
    keys = [
        r["key"]
        for r in csv.DictReader(f, delimiter="\t")
        if r["mode"] == "defer"
        and r["path"] == "star"
        and r["key"].startswith("multiple_bgps/")
    ]
source = Path("original.in").read_text().splitlines()
by_key = dict(line.split("\t", 1) for line in source)
if (
    len(source) != 2658
    or len(by_key) != 2658
    or len(keys) != len(set(keys))
    or len(keys) != 240
):
    raise ValueError("unexpected input")
hot = [f"multiple_bgps/{i}" for i in (385, 282, 283, 122)]
for name, group in (("full", keys), ("hot", hot)):
    with Path(name + ".in").open("x") as out:
        for k in group:
            print(k, by_key[k], sep="\t", file=out)
