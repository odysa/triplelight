"""Transient head reservations on a retained, append-only FIFO.

Budgets include only retained owner payload and temporarily charged
heads. A scalar register remains available when heap capacity is zero.
"""

from collections import Counter
from dataclasses import dataclass
from fractions import Fraction
from functools import cache
from math import isqrt

from .batch import Limits

HEAD = 8


@dataclass(frozen=True)
class Capacity(Limits):
    entry: int
    budget: int

    def __post_init__(self):
        super().__post_init__()
        if type(self.entry) is not int or self.entry < 1:
            raise ValueError("invalid owner size")
        if type(self.budget) is not int or self.budget < self.entry * self.n:
            raise ValueError("insufficient frontier capacity")

    def last(self, start):
        resident = self.ready[start]
        heads = (self.budget - resident * self.entry) // HEAD
        return min(resident, start + max(1, min(self.width, heads)))

    def augment(self, lanes):
        if type(lanes) is not int or not 1 <= lanes <= self.width:
            raise ValueError("invalid augmented width")
        extra = 0 if lanes == 1 else lanes * HEAD
        return Capacity(self.ready, self.width, self.entry, self.budget + extra)

    def phases(self):
        raise ValueError("fixed phases need an explicit capacity rule")

    def backward(self):
        """Record the earliest feasible predecessor of each endpoint."""
        first = [0]
        for i in range(self.n):
            end = self.last(i)
            if end >= len(first):
                first.extend([i] * (end - len(first) + 1))
        at = self.n
        cuts = []
        while at:
            cuts.append(at)
            at = first[at]
        return tuple(reversed(cuts))


def fan(width, initial, position):
    """The owner at position reveals enough new vertices to fill B."""
    n = initial + (width + 1) // 2
    ready = tuple(initial if i <= position else n for i in range(n))
    return Capacity(ready, width, 16, n * 16)


def tail(profile, start):
    cuts = []
    while start < profile.n:
        start = profile.last(start)
        cuts.append(start)
    return tuple(cuts)


def pieces(h, d):
    return 1 + (h - 1 + d - 1) // d


def regime(h, d):
    chi = pieces(h, d)
    return h >= 2 and h - 1 - (chi - 2) * d >= 3


def unit(h, k, d):
    chi = pieces(h, d)
    singleton = Fraction(h * (k + 1), k + h)
    separated = Fraction(chi * (k + 1), k + chi)
    merged = Fraction(chi * (k + 2), k + chi)
    upper = separated if k == 1 else min(singleton, merged)
    return separated, upper


@cache
def compositions(size, limit):
    """Count cut words by (number of parts, singleton parts)."""
    if size == 0:
        return Counter({(0, 0): 1})
    counts = Counter()
    for first in range(1, min(size, limit) + 1):
        for (parts, singles), num in compositions(size - first, limit).items():
            counts[parts + 1, singles + (first == 1)] += num
    return counts


def shifted(groups, singles, k):
    return Fraction(groups * (k + 2) - singles, k + groups)


def hidden(h, k, active):
    return 1 + Fraction(k * (active - 1) * (2 * h - active), 2 * h * (k + active))


def strongest(h, k):
    floor = isqrt((k + 1) * (k + 2 * h)) - k
    options = {max(1, min(h, i)) for i in (floor, floor + 1)}
    return max((hidden(h, k, i), -i) for i in options)
