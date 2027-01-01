"""Select distinct diagnostic cases in corpus order from the untouched first run."""

import csv
from pathlib import Path
from collections import Counter

counts = Counter()
keys = {}
for r in csv.DictReader(Path("../full.tsv").read_text().splitlines(), delimiter="\t"):
    if r["mode"] != "both":
        continue
    k = r["key"]
    if r["state"] == "invalid":
        keys[k] = "invalid"
    elif r["state"] == "memory":
        bucket = (k.split("/")[0], r["peak"] == "0")
        counts[bucket] += 1
        if counts[bucket] <= 3:
            keys[k] = "refusal"
    elif (
        r["state"] == "ok"
        and int(r["rows"]) > 100000
        and r["peak"] == "0"
        and counts["large"] < 4
    ):
        counts["large"] += 1
        keys[k] = "uncharged"
with open("sample.in", "x") as out, open("selection.tsv", "x") as log:
    for line in Path("../full.in").read_text().splitlines():
        k = line.split("\t")[0]
        if k in keys:
            print(line, file=out)
            print(k, keys[k], sep="\t", file=log)
