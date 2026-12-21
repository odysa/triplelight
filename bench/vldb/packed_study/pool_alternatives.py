"""Counterfactual static assignments and separate output staging on the physical controls."""
import argparse
from bisect import bisect_right
import gzip
from itertools import accumulate, pairwise
import json
from pathlib import Path

from check_pool import reference
from output_schedule import POOL
from pool_model import OVERHEAD, PAGE, pages
from pos_stream import CONTROLS
from stream_certificate import require


def split(prefix, room):
    """Longest fitting prefix per write. An oversized singleton is written directly."""
    runs = i = 0
    while i+1 < len(prefix):
        i = max(i+1, bisect_right(prefix, prefix[i]+room, lo=i+1)-1)
        runs += 1
    return runs


def static(trace, unit):
    """Optimal fixed allowance per ascending chain in integer multiples of unit."""
    cuts = [i for i in range(1, len(trace.sizes)) if trace.arrival[i] < trace.arrival[i-1]]
    units = (POOL - 64*(1+len(cuts))) // unit
    require(units >= 0, "more chain metadata than budget")
    costs = [0]*(units+1)
    for a, b in pairwise([0, *cuts, len(trace.sizes)]):
        prefix = list(accumulate(trace.sizes[a:b], initial=0))
        alternatives = []
        for j in range(units+1):
            n = split(prefix, unit*j)
            if not alternatives or n < alternatives[-1][1]:
                alternatives.append((j, n))
                if n == 1:
                    break
        costs = [min(costs[k-j]+n for j, n in alternatives if j <= k)
                 for k in range(units+1)]
    return costs[-1]


def staged(trace, output):
    """Separate contiguous output area and packed retained prefixes, with page rounding."""
    capacity = (POOL - output - OVERHEAD)//PAGE
    pending = {}
    used = writes = 0
    for i in trace.order():
        prefix = pending.pop(i, 0)
        used -= pages(prefix)
        size = prefix + trace.sizes[i]
        require(size <= output, "a whole staged run has to fit the output area")
        if (i+1 == len(trace.sizes) or trace.arrival[i+1] < trace.arrival[i]
                or size + trace.sizes[i+1] > output):
            writes += 1
            continue
        used += pages(size)
        pending[i+1] = size
        while len(pending) > 128 or used > capacity:
            j = max(pending, key=lambda x: (pages(pending[x]), trace.arrival[x]))
            used -= pages(pending.pop(j))
            writes += 1
    require(not pending and not used, "pending staged output")
    return writes


def replay(events):
    with gzip.open(events) as stream:
        setup = json.loads(next(stream))
    result = {}
    for graph in CONTROLS:
        for case, files, _, old, trace, model, _ in reference(graph, setup["snapshots"][graph]):
            if files:
                result[graph + "/" + case] = {
                    "equal_slots": old["runs"][old["winner"]],
                    **{f"dedicated_{u}B": static(trace, u) for u in (8192, 4096, 2048, 1024, 512, 256)},
                    **{f"staged_{k}KiB": staged(trace, k << 10) for k in (32, 64, 96, 128)},
                    "pool": model[0]["runs"],
                }
    totals = {k: sum(row[k] for row in result.values()) for k in next(iter(result.values()))}
    return dict(cases=result, totals=totals)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("events", type=Path)
    args = parser.parse_args()
    print(json.dumps(replay(args.events), indent=2))
