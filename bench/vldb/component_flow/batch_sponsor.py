"""Causal two-event prefixes for the coupled charge."""

from collections import Counter
from fractions import Fraction
from functools import cache
from itertools import product

from .batch_cap import Capacity, compositions
from .batch_cap_discrete import compositions as coefficient
from .batch_edge import prices
from .validate import prove


def fixed(h, k):
    return Fraction(h * (k + 1), k + h)


def wait(h, k):
    size = h - 2
    return Fraction(k + 2 + size * (k + 1), k + 1 + size)


def paired(k, waiting, pieces, singles):
    return Fraction(
        (pieces + 2) * (k + 2) - singles + 1 + (k + 1) * waiting,
        2 * k + pieces + 2 + waiting,
    )


def theorem(h, k, d):
    return k in (2, 3) and h == d + 2 and d >= 3


def contingent(h, k, d):
    """Recount independently of the repeated-prefix geometry checks."""
    target = prices(h, k, d)["coupled"]
    known = compositions(h - 1, d)
    summaries = []
    for waiting in range(h - 3):
        histogram = Counter()
        for n in range(1, h):
            for a in range(n + 1):
                count = coefficient(h - 1, n, a, d)
                prove(count == known[n, a], "different bounded composition counts")
                if count:
                    histogram[paired(k, waiting, n + 1, a + 1)] += count
        below = sum(count for price, count in histogram.items() if price < target)
        summaries.append((min(histogram), sum(histogram.values()), below))
    early, later = fixed(h, k), wait(h, k)
    floor = min(early, later, summaries[0][0])
    if theorem(h, k, d):
        prove(k + 2 - target >= 1 + Fraction(1, d - 1), "extra singleton price")
        prove(floor == target and all(row[2] == 0 for row in summaries), "causal obstruction")
    return target, early, later, floor, summaries


@cache
def frontier(h, end, target):
    """The post-drop target starts at the last owner of the second wide group."""
    n = 6 * h + (h + 1) // 2
    ready = []
    for i in range(n):
        if not end:
            value = i + h if i < h else n
        elif i < end - 2:
            value = i + h
        elif i < (target if target else end + h - 2):
            value = end + h - 2
        elif i == target:
            value = target + h
        else:
            value = n
        ready.append(value)
    return Capacity(tuple(ready), h, 16, 16 * n)


def check(h, d, t, width, s, second):
    end = t + width
    at = end + s + second - 1 if second else 0
    base = frontier(h, end, at)
    online = base.augment(d)
    prove(online.last(t) == t + h, "learner cannot choose first width")
    prove(base.last(end - 2) == end + h - 2, "missing sponsor readiness")
    if second:
        prove(online.last(end + s) == end + h - 2, "wrong waiting period")
        prove(end - 2 < at <= base.last(end - 2), "sponsor length")
        prove(base.last(at) == at + h, "target unavailable")
        prove(online.last(at + 1) == at + 1 + d, "unexpected post-drop capacity")
    else:
        prove(s == h - 2, "incomplete waiting prefix")
    return end, at


def geometry(h, d):
    for t, first in product(range(h), range(2, h + 1)):
        yield (t, first, h - 2, 0), check(h, d, t, first, h - 2, 0)
        for s in range(h - 3):
            for second in range(2, h - 1 - s):
                key = t, first, s, second
                yield key, check(h, d, *key)
