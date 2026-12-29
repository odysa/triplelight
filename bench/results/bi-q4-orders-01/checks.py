"""Small independent checks of the parity bound and exported witnesses."""
from collections import Counter, defaultdict
from itertools import combinations, product
import csv
import json

from witness import F32, TICKS, add, histograms, lower_bound


def short_suffixes():
    # Every residue class in both possible initial states, with equal
    # multisets. Check even gaps and odd endpoints, including d=1 where
    # the necessary length need not be sufficient.
    for n in range(1, 6):
        for initial in (1 << 25, (1 << 25) + 4):
            outcomes = defaultdict(set)
            for word in product(range(56, 64), repeat=n):
                s = initial
                for x in word:
                    s = F32.unpack(F32.pack(s + x))[0]
                outcomes[tuple(sorted(word))].add(int(s))
            for totals in outcomes.values():
                for a, b in combinations(sorted(totals), 2):
                    assert lower_bound(a, b) <= n
    for edge in (1 << 24, 1 << 25):
        for s in range(edge-1024, edge+1, 4):
            for x in (50, 51, 52, 53, 998, 999):
                assert add(s, x) == F32.unpack(F32.pack(s+x))[0]


def exported(files):
    records = list(csv.DictReader(files["certificate.tsv"].decode().splitlines(), delimiter="\t"))
    orders = json.loads(files["orders.json"])
    assert len(orders) == len(records) == 40
    for k, (recipe, raw, counts) in enumerate(zip(orders, records, histograms())):
        row = {key: int(value) for key, value in raw.items()}
        assert row["feature"] == k
        base = Counter({i: c for i, c in enumerate(recipe["histogram"]) if c})
        assert sum(base.values()) == row["n"] - 2048
        base.update(recipe["common"])
        assert base.total() == row["n"] - row["suffix"]
        for side in ("stock", "other"):
            assert len(recipe[side]) == row["suffix"]
            observed = base + Counter(recipe[side])
            assert observed == Counter({i: c for i, c in enumerate(counts) if c})
            s = row["base"]
            for x in recipe["common"] + recipe[side]:
                s = F32.unpack(F32.pack(s+x))[0]
            assert s == row[side + "_witness"]
            assert F32.unpack(F32.pack(s / row["n"]))[0] * TICKS == row[side + "_ticks"]


def exercise(files, confirm):
    short_suffixes()
    exported(files)
    for key in files:
        changed = files.copy()
        changed[key] = b"!" + files[key][1:]
        try:
            confirm(changed)
        except AssertionError:
            continue
        raise AssertionError("unchecked export: " + key)
