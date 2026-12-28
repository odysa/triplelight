"""Independent enumeration of all consecutive-use interval subsets on tiny traces."""

import json
import sys
from itertools import product
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import tiny


def prices(width, k, editions, dirty):
    # In this second test, one row and one or two columns suffice. A single
    # missing key costs two. Both keys, when present, cost three together.
    visits, arcs = {}, []
    batches = []
    for e, series in enumerate(editions):
        for mask in series:
            time = len(batches)
            batches.append(mask)
            for word in range(width):
                key = 1 << word
                if not key & mask:
                    continue
                if key in visits:
                    start, then = visits[key]
                    if not any(cut & key for cut in dirty[then:e]):
                        arcs.append((start, time, key, e - then))
                visits[key] = time, e

    costs = {}
    for chosen in range(1 << len(arcs)):
        occupation = [0] * len(batches)
        hits = [0] * len(batches)
        outgoing = [0] * len(batches)
        fees = 0
        for idx, (a, b, key, span) in enumerate(arcs):
            if not chosen & (1 << idx):
                continue
            for t in range(a, b):
                occupation[t] += 1
            hits[b] |= key
            outgoing[a] |= key
            fees += span
        if max(occupation, default=0) > k:
            continue
        rental = sum((0, 2, 2, 3)[demand & ~hit] for demand, hit in zip(batches, hits, strict=True))
        writes = sum((saved & ~hit).bit_count() for saved, hit in zip(outgoing, hits, strict=True))
        costs[chosen] = (rental + writes + fees, hits, outgoing, fees)

    pruned = None
    deletions = 0
    span_stats = {}
    cross = sum(1 << j for j, (_, _, _, span) in enumerate(arcs) if span)
    for chosen, (cost, hits, outgoing, fees) in costs.items():
        tiny.check(costs[chosen & ~cross][0] <= cost + 2 * fees, "simultaneous deletion")
        keep = True
        for idx, (a, b, key, span) in enumerate(arcs):
            if not span or not chosen & (1 << idx):
                continue
            prev = int(bool(hits[a] & key))
            follow = int(bool(outgoing[b] & key))
            upper = 1 + prev + follow - span
            delta = costs[chosen ^ (1 << idx)][0] - cost
            tiny.check(delta <= upper, "single deletion", delta, upper)
            if upper <= 0:
                keep = False
            label = str((span, prev, follow))
            span_stats[label] = max(span_stats.get(label, delta), delta)
            deletions += 1
        if keep and (pruned is None or cost < pruned):
            pruned = cost

    total = min(value[0] for value in costs.values())
    reset = min(value[0] for value in costs.values() if not value[3])
    tiny.check(pruned == total, "pruning")
    return reset, total, len(costs), deletions, span_stats


def cases(width, m, length):
    orders = list(tiny.words(range(1, 1 << width), length))
    for editions in product(orders, repeat=m):
        for dirty in product(range(1 << width), repeat=m - 1):
            yield editions, dirty


def main():
    report = dict(cases=0, interval_plans=0, deletions=0, max_delta={})
    for width, m, length in ((2, 2, 2), (2, 3, 1), (1, 3, 2), (1, 4, 2), (1, 5, 1)):
        for k in range(width + 1):
            machine = tiny.Tiny(1, width, k)
            for demands, dirty in cases(width, m, length):
                r, o, plans, deletions, stats = prices(width, k, demands, dirty)
                trace = tuple(machine.edition(d) for d in demands)
                dr, do, _ = machine.validate(trace, dirty)
                tiny.check((r, o) == (dr, do), demands, k, dirty)
                report["cases"] += 1
                report["deletions"] += deletions
                report["interval_plans"] += plans
                for label, delta in stats.items():
                    out = report["max_delta"]
                    out[label] = max(out.get(label, delta), delta)
    print(json.dumps(report, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
