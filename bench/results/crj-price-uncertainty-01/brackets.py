"""What can a finite set of exact scalar cuts certify about unknown prices?"""

from fractions import Fraction as Q
from itertools import combinations
from math import ceil, floor


def _check(ok, message):
    if not ok:
        raise ValueError(message)


def interval(r, cells, samples):
    """Bound the offline scalar game. samples[p] is the exact minimum E+pU.

    Return a common lower bound, a randomized upper bound and a pure upper
    bound. The prices are nonnegative integers. Plans buy integral events.
    """
    _check(type(r) is int and r > 0, "invalid multiplicity bound")
    _check(type(cells) is int and cells > 0, "positive cell minimum required")
    _check(0 in samples and all(type(a) is int and a >= 0 and type(v) is int
                               for a, v in samples.items()), "price samples")
    steps = samples[0]
    _check(cells <= steps <= r * cells, "incompatible endpoint minima")
    lower = max(Q(v, steps + a * cells) for a, v in samples.items())
    # (p, intercept at p, smallest and largest possible slope at that price)
    offers = [(0, r * cells, cells, cells)]
    pure = Q(r * cells, steps)
    for a, v in sorted(samples.items()):
        lo = max(cells, ceil(Q(v, a + r)))
        hi = floor(Q(v, a + 1))
        for b, w in samples.items():
            if a < b:
                lo = max(lo, ceil(Q(w - v, b - a)))
            elif a > b:
                hi = min(hi, floor(Q(v - w, a - b)))
        _check(lo <= hi and v <= (r + a) * cells, "infeasible support at price " + str(a))
        pure = min(pure, max(Q(hi, cells), Q(v - a * lo, steps)))
        offers.append((a, v, lo, hi))

    # At a new price, the most expensive support for a known minimum
    # uses the low slope to its left and the high slope to its right.
    lines = {(v - a * u, u) for a, v, lo, hi in offers for u in (lo, hi)}
    tests = {Q(a) for a in samples}
    for (intercept, slope), (other, rate) in combinations(lines, 2):
        if rate != slope:
            p = Q(other - intercept, slope - rate)
            if p > 0:
                tests.add(p)

    def envelope(p):
        cost = min(v + (p - a) * (lo if p < a else hi) for a, v, lo, hi in offers)
        return cost / (steps + p * cells)

    upper = max(map(envelope, tests))
    _check(1 <= lower <= upper <= pure, "envelope bounds")
    return lower, upper, pure
