"""Independent finite checks for endpoint residues, admissible only on frozen profiles."""

from bisect import bisect_right
from fractions import Fraction
from itertools import product

from .batch_residue import cuts, optimum
from .validate import prove


class Intervals:
    """Allow any exogenous endpoint ceiling. Readiness need not be monotone."""

    def __init__(self, width, ends):
        self.width = width
        self.n = len(ends)
        self.last = ends.__getitem__


def profiles(n, h):
    for ends in product(*(range(i + 1, min(i + h, n) + 1) for i in range(n))):
        yield ends, Intervals(h, ends)


def endpoints(profile, clip):
    """For each owner and color find the exclusive endpoint containing it."""
    arrays = []
    for color in range(profile.width):
        order = tuple(cuts(profile, color, clip=clip))
        start = 0
        for end in order:
            prove(start < end <= profile.last(start), "infeasible step")
            start = end
        prove(start == profile.n, "unfinished partition")
        arrays.append(tuple(order[bisect_right(order, i)] for i in range(profile.n)))
    return tuple(arrays)


def occupied(cuts_by_color, active):
    return sum(len({line[i] for i in active}) - 1 for line in cuts_by_color)


def check(profile):
    h = profile.width
    exact, clipped = (endpoints(profile, clip) for clip in (False, True))
    intervals = forcings = supports = losses = attained = 0
    first_loss = None
    for t in range(profile.n):
        for j in range(t + 1, profile.last(t) + 1):
            intervals += 1
            for end in range(t + 2, j + 1):
                prove(exact[end % h][t] == end, "endpoint not forced")
                forcings += 1
            for mask in range(1, 1 << (j - t)):
                supports += 1
                active = tuple(t + i for i in range(j - t) if mask >> i & 1)
                m = len(active)
                allowance = (m - 1) * (2 * h - m) // 2
                actual = occupied(exact, active)
                prove(actual <= allowance, "excess occupied batches")
                attained += actual == allowance
                other = occupied(clipped, active)
                if other > allowance:
                    losses += 1
                    first_loss = first_loss or (t, j, mask, other, allowance)
    return intervals, forcings, supports, attained, losses, first_loss


TARIFFS = (0, Fraction(1, 4), 1, 3, 16, 256)


def curves(h):
    # Integrate the adversarial cost over all h positions, independently
    # of both the closed expression and the derivative's stationary point.
    excess = tuple(Fraction(sum(min(m - 1, h - r) for r in range(1, h + 1)), h) for m in range(1, h + 1))
    prove(1 + max(excess) == Fraction(h + 1, 2), "fixed seek ratio")
    for p in TARIFFS:
        values = tuple(1 + p * value / (p + m) for m, value in enumerate(excess, 1))
        maximum = max(values)
        winners = tuple(m for m, value in enumerate(values, 1) if value == maximum)
        prove(optimum(h, p) == (maximum, winners), "integer suffix maximum")
        yield (h, p), (maximum, winners)
