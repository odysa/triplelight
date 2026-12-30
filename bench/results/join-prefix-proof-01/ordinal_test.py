"""Direct enumeration of address intervals and a ranked-cycle witness."""
from collections import Counter, defaultdict
from itertools import chain, combinations, product
from pathlib import Path
import argparse
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from coordinates import disclosure
from ordinal import address, split_runs, window


def ranked_cycle(k):
    # Labels x1,...,x2k get even IDs. Odd IDs are visible markers.
    m = 4*k-1
    pairs = list(range(0, 2*k-1, 2)) + list(range(1, 2*k-1, 2))
    ranked = set()
    pos = 0
    rows = []
    for i in pairs:
        l, h = 2*i, 2*i+2
        row = []
        if l:
            ranked.add(pos)
            row.append(l-1)
            pos += 1
        row.append(l)
        pos += 1
        if h+1 < m:
            ranked.add(pos)
            row.append(h+1)
            pos += 1
        rows.append(tuple(row))
    cut = sum(map(len, rows[:k]))
    anchors = tuple(range(2,m-1,2))
    ranked.update(range(pos, pos+len(anchors)))
    rows.extend((anchors,(m-1,)))
    weights = [1] * m
    # Each odd-even pair except the last differs by +1.
    # The last difference makes the two totals equal.
    for i in range(k):
        weights[4*i] = 3*i + 1
        weights[4*i+2] = 3*i + (2 if i<k-1 else 2-k)
    target = sum(weights[x] for x in chain.from_iterable(rows[:k]))
    if address(weights, rows, target, ranked=ranked) != (cut, 0):
        raise AssertionError((k,"equality missed"))
    weights[0] += 4*k
    if window(split_runs(weights, rows, ranked=ranked), cut) is not None:
        raise AssertionError((k,"inequality missed"))
    return cut


def expected(weights, options):
    cols = list(zip(*(chain.from_iterable(rs) for rs in options), strict=True))
    sums = [0]*len(options)
    out = []
    for col in cols:
        values = [weights[a] for a in col]
        out.append((sums[0], sums[0]+min(values)) if len(set(sums))==1 else None)
        sums = [s+w for s,w in zip(sums,values,strict=True)]
    return out


def audit(m, extent):
    counts = Counter()
    profiles = [tuple(range(m)), tuple(1+(j//2)%2 for j in range(m)), (0,)*m]
    if m == 4:
        profiles.append((1,2,4,3))
    for size in range(1,4):
        for lengths in product(range(1,m+1), repeat=size):
            if sum(lengths) > extent:
                continue
            fillings = list(product(*(combinations(range(m), s) for s in lengths)))
            for pattern in product(range(3), repeat=sum(lengths)):
                fixed = [j for j,x in enumerate(pattern) if x==1]
                ranked = [j for j,x in enumerate(pattern) if x==2]
                groups = defaultdict(list)
                for rs in fillings:
                    key = tuple(sorted(chain.from_iterable(rs))), disclosure(rs,fixed,ranked)
                    groups[key].append(rs)
                for choices in groups.values():
                    counts["groups"] += 1
                    counts["fillings"] += len(choices)
                    # Every ambiguous case, plus representatives of
                    # singleton classes at a fixed interval.
                    if len(choices)==1 and counts["groups"]%127:
                        continue
                    counts["tested"] += 1
                    for weights in profiles:
                        truth = expected(weights, choices)
                        for rows in choices:
                            data = split_runs(weights, rows, fixed, ranked)
                            for i, value in enumerate(truth):
                                actual = window(data, i)
                                if actual != value:
                                    raise AssertionError((m,pattern,rows,weights,i,actual,value,choices))
                                counts["queries"] += 1
                                if value is not None:
                                    counts["fixed_starts"] += 1
                                    counts["certified_ranks"] += value[1]-value[0]
    return dict(m=m, **counts)


if __name__ == "__main__":
    options = argparse.ArgumentParser()
    options.add_argument("--small",action="store_true")
    small = options.parse_args().small
    for k in range(2,17):
        ranked_cycle(k)
    if address((10,11),((0,),(1,)),9) != (0,9) or address((10,11),((0,),(1,)),10) is not None:
        raise AssertionError("partial first-slot coverage")
    for m in range(2,4 if small else 5):
        print(json.dumps(audit(m, 3 if small else 5),sort_keys=True),flush=True)
