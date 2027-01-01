"""Recompute exact output volume without enumerating disconnected products."""

from collections import Counter
import math
from pathlib import Path
import csv
import sys


def require(ok, context):
    if not ok:
        raise ValueError(context)


def lines(path):
    return [line.split() for line in Path(path).read_text().splitlines()]


def main(ledger):
    data = {
        r["key"]: r
        for r in csv.DictReader(ledger.open(), delimiter="\t")
        if r["mode"] == "both" and r["key"].startswith("multiple_bgps/")
    }
    classes = lines("classes.tsv")
    require(
        len(classes) == len(data) == 681 and [r[0] for r in classes] == list(data),
        "roster",
    )
    shape = {}
    stats = Counter()
    for k, n, c, w, label in classes:
        n, c, w = map(int, (n, c, w))
        require(1 <= c <= n and c <= w <= 3 * n, k)
        require((label == "connected") == (c == 1), k)
        shape[k] = (n, c, w)
        stats[c == 1, data[k]["state"]] += 1
    print("connected, state", dict(sorted(stats.items())))
    atoms = lines("atoms.txt")
    require(len(atoms) == 279, "atoms")
    counts = {}
    for i, (k, v) in enumerate(atoms, 1):
        require(k == f"atom/{i}" and 0 <= int(v) <= 1253567798, k)
        counts[i] = int(v)
    products = lines("factors.tsv")
    require(len(products) == len(set(r[0] for r in products)) == 227, "products")
    used = set()
    volumes = []
    refusal = []
    outcomes = Counter()
    for k, width, *indices in products:
        w = int(width)
        require(shape[k] == (len(indices), len(indices), w), k)
        factors = [counts[int(i)] for i in indices]
        used.update(map(int, indices))
        n = math.prod(factors)
        r = data[k]
        size = n * w * 8
        require(int(r["rows"]) <= n, k)
        if r["state"] == "ok":
            require(int(r["rows"]) == n, k)
        if r["state"] == "memory":
            refusal.append(size)
        volumes.append((size, k, n, w))
        outcomes[r["state"], size > 16 << 20] += 1
    require(used == set(counts), "unused atom")
    print("state, over 16 MiB if flat", dict(sorted(outcomes.items())))
    print("memory cases", len(refusal))
    for threshold in (16 << 20, 1 << 30, 1 << 40, 1 << 50):
        print("above", threshold, sum(n > threshold for n in refusal))
    for size, k, n, w in sorted(volumes, reverse=True)[:5]:
        print(k, n, w, size)
    for size, k, n, w in volumes:
        if k in ("multiple_bgps/586", "multiple_bgps/31"):
            print(k, n, w, size)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
