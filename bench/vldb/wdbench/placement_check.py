"""Verify a fixed geometric cover independently of the solver's search order or incumbent."""
from bisect import bisect_left
from collections import Counter
from functools import lru_cache

from audit_pack import require
from lifetime import interval_pairs
from placement import BASE, CAP, CEILING
from source_fences import MASK_HEADER


def audit(axis, requests, panel, *, header=MASK_HEADER, ceiling=CEILING, base=BASE):
    """Recover concrete choices and cover all remaining rectangles using the emitted antichains."""
    counters = Counter()
    jobs = {(i,j): positions for i,j,positions in interval_pairs(requests)}

    @lru_cache(maxsize=65536)
    def reads(start, stop, cap):
        n = 0
        while start < stop:
            previous = bisect_left(axis, axis[stop]-cap, start, stop)
            require(previous < stop, "invalid grouping")
            stop, n = previous, n+1
        return n

    @lru_cache(maxsize=65536)
    def cold(i, held):
        request = requests[i].hit(held, False, True)
        return reads(*request.demand, request.cap)

    regular = [cold(i, 0) for i in range(len(requests))]
    require(sum(regular) == base, "wrong initial read count")

    def intersection(a, b, span):
        first = max(a, span[0])
        last = min(b, span[1])
        return axis[last]-axis[first] if first < last else 0

    def check(row):
        positions = jobs[tuple(row["pair"])]
        first, last = requests[positions[0]].core
        later = set(positions[1:])
        candidate_count = sum(end-bisect_left(axis, axis[end]-ceiling+header, first, end)
                              for end in range(first+1, last+1))
        require(candidate_count == row["candidates"], "wrong frame-pair count")
        counters["candidates"] += candidate_count

        def outcome(a, b, paid, upper):
            # Every event is charged separately, including unrelated or cold requests.
            # For boxes, [a,b) contains all placements and upper bounds removable bytes.
            cost = excess = saved = 0
            for i in range(positions[0], positions[-1]+1):
                if i in later:
                    quote = requests[i].hit(paid, False, True)
                    low, high = quote.demand
                    remain = reads(low, min(a, high), quote.cap)+reads(max(low, b), high, quote.cap)
                    mandatory = axis[high]-axis[low]-min(upper, intersection(a,b,quote.demand))
                    actual = max(remain, (mandatory+quote.cap-1)//quote.cap)
                    saved += min(upper, intersection(a,b,quote.visible))
                else:
                    actual = cold(i, paid)
                cost += actual-regular[i]
                excess = max(cost, excess)
            return cost, excess, saved

        for field in ("edges", "accepted"):
            for d,p,v,q in row[field]:
                matched = False
                for a in range(first, last):
                    target = axis[a]+q-header
                    b = bisect_left(axis, target, a+1, last+1)
                    if b > last or axis[b] != target or (field == "edges" and a != first and b != last):
                        continue
                    if outcome(a, b, q, q-header) == (d, p, v):
                        matched = True
                        break
                require(matched, "missing physical placement")
                counters[field] += 1

        if row["nodes"].get("pending"):
            counters["unresolved"] += 1
            return
        proof = [*row["accepted"], *row["open"], (0,0,0,0)]
        pending = [(first, last-1, first+1, last)]
        while pending:
            counters["boxes"] += 1
            require(counters["boxes"] <= CAP, "verification cap")
            x, y, z, w = pending.pop()
            if x >= w:
                continue
            # Directly minimize over all legal starts. For one start the
            # earliest feasible end is the cheapest, with no RMQ structure.
            least = min(axis[max(z,i+1)]-axis[i] for i in range(x,min(y+1,w)))
            if least+header > ceiling:
                continue
            optimistic = outcome(x, w, least+header, min(ceiling-header, axis[w]-axis[x]))
            d, p, v = optimistic
            if any(dx <= d and px <= p and vx >= v for dx,px,vx,_ in proof):
                continue
            require(x < y or z < w, "uncovered placement")
            if y-x > w-z:
                cut = (x+y)//2
                pending.extend(((cut+1,y,z,w), (x,cut,z,w)))
            else:
                cut = (z+w)//2
                pending.extend(((x,y,cut+1,w), (x,y,z,cut)))
    for cell in panel["tree"]:
        check(cell)
    return dict(counters)


if __name__ == "__main__":
    import argparse
    import json
    from pathlib import Path

    from paired_geometry import capture, sparse
    from paired_scope import pinned
    from placement_replay import FILE, read, replay
    from placement_study import instances

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("store", type=Path)
    parser.add_argument("archive", type=Path, nargs="?", default=FILE)
    args = parser.parse_args()
    evidence = read(args.archive)
    replay(evidence)
    private = pinned(args.source)
    axes, tables, proof = capture(private, args.store)
    terms, traces = sparse(args.store, tables, proof, 0)
    schedules = instances(private, axes[0], tables[0], proof, terms, traces[0][0])
    output = {name: audit(axes[0], rows, evidence["cases"][name]) for name,rows in schedules.items()}
    print(json.dumps(output, sort_keys=True))
