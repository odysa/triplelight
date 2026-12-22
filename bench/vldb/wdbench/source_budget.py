"""Bound local scratch grants and extra source reads using the fixed WDBench rank certificate."""
import argparse
from bisect import bisect_right
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from itertools import combinations
import json
from pathlib import Path

from audit_pack import require
from paired_geometry import capture, sparse
from paired_scope import pinned
from prepare import digest
from source_fences import NET_POOL, words
from source_screen import evaluate, groups, signature, verify


EVIDENCE = "f09dd8752fefc1dc586475531620cb7b45f562733f61e0cd2df01f3fdedb0dbe"
CONTROL = 256 << 10
FRAME = 6171
FLOORS = (None, FRAME, *(k << 10 for k in (8, 16, 32, 64, 128, 192, 224, 240, 256)))
COMPETING = tuple(k << 10 for k in (0, 32, 64, 128, 192, 256))


@dataclass(frozen=True)
class Cost:
    fixed: int
    adjustable: int

    def ask(self, floor):
        return self.fixed + min(CONTROL if floor is None else floor, self.adjustable)


def price(offsets, spans):
    """Pay for simultaneous readers only above one candidate batch."""
    require(2 <= len(spans) <= 4, "unseen arity")
    lengths = [offsets[s.stop] - offsets[s.first] for s in spans]
    source = min(CONTROL, lengths[0]) if spans[0].stop - spans[0].first <= 64 else CONTROL
    target = min(CONTROL, max(lengths[1:]))
    rows = spans[0].rows
    if rows <= 1024:
        return Cost(max(source, target) + 12288 + 56*rows + 4096, 0)
    # Source and largest target pay 12 KiB each, the remaining 61,440 B
    # covers word arrays, windows and staging for one to three targets.
    return Cost(86016 + target, source)


@dataclass(frozen=True)
class Scenario:
    whole: bool
    origin: int
    interior: tuple
    outer: tuple
    low: Cost
    high: Cost


def scenarios(pool, offsets, operands):
    for _, group in groups(pool):
        for count in range(2, len(group)+1):
            for subset in combinations(group, count):
                sides = [operands.get(k) for k in subset]
                if not all(sides):
                    continue
                sides.sort(key=lambda p: p.rows)
                source = sides[0]
                if sides[-1].rows <= 16 * source.rows:
                    continue
                low, high = max(p.low for p in sides), min(p.high for p in sides)
                require(source.rows < sides[1].rows and words(low, high) > 1024, "unseen tie or width")
                enclosed = [side.enclosed(low, high) for side in sides]
                a, b = price(offsets, enclosed), price(offsets, sides)
                require(bool(a.adjustable) == bool(b.adjustable) and a.fixed <= b.fixed
                        and a.adjustable <= b.adjustable, "unresolved batch choice")
                yield Scenario(count == len(group), source.origin, enclosed[0].interior,
                               (source.first, source.stop), a, b)


def calls(offsets, span, cap):
    """Greedy grouping is optimal for contiguous frame requests at one cap."""
    first, stop = span
    n = 0
    while first < stop:
        end = bisect_right(offsets, offsets[first]+cap, first+1, stop+1)-1
        require(end > first, "frame exceeds the granted cap")
        first = end
        n += 1
    return n


def compare(plan, floor, free, count):
    low, high = plan.low, plan.high
    if low.ask(floor) > free:
        return "decline", ()
    if high.ask(floor) > free:
        return "uncertain", ()
    if high.ask(None) <= free:
        return "full", (0, 0)
    # Removing either boundary cannot increase the minimum call count.
    # Any actual demand J satisfies interior ⊆ J ⊆ outer. The old run
    # count uses the same J with hypothetical full funding.
    require(0 < low.adjustable and free >= high.fixed, "invalid shrink")
    smallest, largest = free-high.fixed, free-low.fixed
    first, last = plan.interior, plan.outer
    base_lo, base_hi = count(first, CONTROL), count(last, CONTROL)
    extra_lo = max(0, count(first, min(CONTROL, largest)) - base_hi)
    extra_hi = count(last, min(CONTROL, smallest)) - base_lo
    require(0 <= extra_lo <= extra_hi, "invalid grouped-read bounds")
    return ("trimmed" if low.ask(None) > free else "full_or_trimmed"), (extra_lo, extra_hi)


def panel(plans, offsets):
    @lru_cache(maxsize=4096)
    def reads(span, cap):
        return calls(offsets, span, cap)

    totals = []
    for competing in COMPETING:
        for floor in FLOORS:
            states = Counter()
            least = most = paid_lo = paid_hi = 0
            for plan in plans:
                state, delta = compare(plan, floor, NET_POOL-competing, reads)
                states[state] += 1
                if delta:
                    least += delta[0]
                    most += delta[1]
                    paid_lo += min(plan.low.ask(None), NET_POOL-competing)
                    paid_hi += min(plan.high.ask(None), NET_POOL-competing)
            totals.append(dict(competing=competing, floor=floor, states=states, extra_calls=[least, most],
                               granted_bytes=[paid_lo, paid_hi]))
    facts = [[p.low.fixed, p.low.adjustable, p.high.fixed, p.high.adjustable,
              reads(p.interior, CONTROL), reads(p.outer, CONTROL)] for p in plans]
    return dict(cases=len(facts), fixed=sum(a == c and b == d for a, b, c, d, *_ in facts),
                full_grouped_calls=[sum(row[j] for row in facts) for j in (-2, -1)],
                trailing_retry_upper=len(facts),
                max_workspace=max(r[2]+r[3] for r in facts), records_sha256=signature(facts), cells=totals)


def study(pool, axis, table, proof, terms, traces):
    base, _ = evaluate(pool, axis, table, proof, terms, traces)
    require(digest((json.dumps(base, indent=2, sort_keys=True)+"\n").encode()) == EVIDENCE,
            "source eligibility record changed")
    _, operands = verify(pool, axis, table, proof, terms, traces)
    plans = list(scenarios(pool, axis, operands))
    whole = [s for s in plans if s.whole]
    require(len(plans) == base["subsets"]["placements"]
            and len(whole) == base["shapes"]["all"]["skew_full"], "omitted scenario")
    return dict(basis=EVIDENCE, budget=NET_POOL, cohort=base["subsets"]["counts"],
                subsets=panel(plans, axis), whole=panel(whole, axis))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("store", type=Path)
    args = parser.parse_args()
    corpus = pinned(args.source)
    native, tables, identity = capture(corpus, args.store)
    lookup, data = sparse(args.store, tables, identity, 0)
    result = study(corpus, native[0], tables[0], identity, lookup, data[0][0])
    print(json.dumps(result, indent=2, sort_keys=True))
