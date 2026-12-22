"""Exhaust translated integer masks, comparing the small-state DP to all bases."""
from bisect import bisect_right
from collections import Counter
from functools import reduce
from itertools import combinations
from operator import and_, or_
from random import Random


def cover(xs, base):
    return reduce(or_, (x-base for x in xs), 0)


def solve(xs, width, tally):
    minimum = min(xs)
    offsets = [x-minimum for x in xs]
    events = [(0, (0, 0))]
    if minimum+1 < 1 << width:
        events.append((minimum+1, (width+1, 0)))
    for j in reversed(range(width)):
        unit = 1 << j
        lo, hi = 0, unit
        for d in offsets:
            cut = unit-(d & (unit-1))
            if d & unit:
                lo = max(lo, cut)
            else:
                hi = min(hi, cut)
        keys = {t % unit for t, _ in events}
        if lo < hi:
            keys.update((lo, hi % unit))

        def best(t, bit):
            query = t + bit*unit
            pos = bisect_right(events, query, key=lambda pair: pair[0])-1
            count, upper = events[pos][1]
            if count > width:
                return width+1, 0
            return count+int(bit or not lo <= t < hi), upper + bit*unit

        reduced = []
        for t in sorted(keys):
            current = min(best(t, 0), best(t, 1))
            if not reduced or current != reduced[-1][1]:
                reduced.append((t, current))
        assert len(reduced) <= len(events) + 2
        events = reduced
        tally["maximum"] = max(tally["maximum"], len(events))
    assert len(events) == 1
    score, shift = events[0][1]
    assert 0 <= shift <= minimum and cover(xs, minimum-shift).bit_count() == score
    return score, shift


def direct(xs):
    return min((cover(xs, b).bit_count(), min(xs)-b)
               for b in (min(xs), reduce(and_, xs)))


def brute(xs):
    return min((cover(xs, b).bit_count(), min(xs)-b) for b in range(min(xs)+1))


def enumerate_bases(tally):
    first = None
    for width in range(1, 9):
        for n in range(1, 1 + min(8, (1 << width), (16 if width <= 4 else 3 if width <= 6 else 2))):
            for xs in combinations(range(1 << width), n):
                outcome = solve(xs, width, tally)
                assert outcome == brute(xs)
                if outcome[0] < direct(xs)[0]:
                    if first is None:
                        first = xs, outcome, direct(xs)
                    tally["strict"] += 1
                tally["exhausted"] += 1
    return first


def deposit(mask, x):
    y = 0
    while mask:
        bit = mask & -mask
        if x & 1:
            y |= bit
        x >>= 1
        mask -= bit
    return y


def extract(mask, y):
    value = bit = 0
    while mask:
        if y & (mask & -mask):
            value |= 1 << bit
        bit += 1
        mask &= mask-1
    return value


def pred(tally):
    n = 1 << 8
    for mask in range(n):
        values = [deposit(mask, i) for i in range(1 << mask.bit_count())]
        for t in range(n):
            missing = t & ~mask
            largest = t | ((1 << missing.bit_length())-1)
            upper = extract(mask, largest)+1
            assert upper == bisect_right(values, t)
            assert upper-int(missing == 0) == bisect_right(values, t-1)
            tally["rank"] += 1


def large(tally):
    rng = Random(0x10ED04B)
    for count in range(1, 65):
        for _ in range(24):
            xs = [rng.getrandbits(64) for _ in range(count)]
            optimum = solve(xs, 64, tally)
            assert optimum <= direct(xs)
            capped = [min(xs) & 127, *xs]
            assert solve(capped, 64, tally) == brute(capped)
            tally["full"] += 1
    for gap in range(3, 63):
        xs = [1, (1 << gap)]
        assert solve(xs, 64, tally) == (2, 1)
        tally["borrow"] += 1


def main():
    tally = Counter()
    first = enumerate_bases(tally)
    pred(tally)
    large(tally)
    print(first)
    print(*(tally[k] for k in ("exhausted", "strict", "maximum", "rank", "full", "borrow")))


if __name__ == "__main__":
    main()
