"""Batch selection over a fixed full-exposure posting sweep.

Cuts are exclusive owner indices. Positive support ends checking after
the first witness, leaving any later batches unexecuted.
"""

from dataclasses import dataclass
from fractions import Fraction
from math import inf
from typing import NamedTuple

from .model import Instance, sweep


class Cost(NamedTuple):
    primary: int
    fixed: int
    supported: bool

    @property
    def total(self):
        return self.primary + self.fixed


@dataclass(frozen=True)
class Limits:
    ready: tuple[int, ...]
    width: int

    def __post_init__(self):
        if not self.ready or type(self.width) is not int or self.width < 1:
            raise ValueError("invalid capacity")
        previous = 0
        for i, end in enumerate(self.ready):
            if type(end) is not int or not i < end <= self.n or end < previous:
                raise ValueError("invalid discovery order")
            previous = end

    @property
    def n(self):
        return len(self.ready)

    @property
    def all_ready(self):
        return self.ready[0] == self.n

    def last(self, start):
        return min(start + self.width, self.ready[start])

    def partitions(self, start=0):
        if start == self.n:
            yield ()
            return
        for end in range(start + 1, self.last(start) + 1):
            for tail in self.partitions(end):
                yield (end, *tail)

    def spans(self, cuts):
        start = 0
        for end in cuts:
            if start == self.n or type(end) is not int or not start < end <= self.last(start):
                raise ValueError("infeasible cut")
            yield start, end
            start = end
        if start != self.n:
            raise ValueError("missing owner")

    def greedy(self):
        cuts = []
        start = 0
        while start < self.n:
            start = self.last(start)
            cuts.append(start)
        return tuple(cuts)

    def phases(self):
        """At width two, split an unavailable pair into singletons."""
        if self.width > 2 and not self.all_ready:
            raise ValueError("full-width phase analysis requires complete readiness")
        for first in range(1, self.width + 1):
            cuts = []
            start = 0
            for end in (*range(first, self.n, self.width), self.n):
                if end > self.last(start):
                    cuts.append(start + 1)
                cuts.append(end)
                start = end
            yield tuple(cuts)


class Oracle:
    """Memoize batch bills for a suffix DP with deterministic ties."""

    def __init__(self, lanes, data):
        if len(data.primary) != lanes.n:
            raise ValueError("owner count mismatch")
        self.lanes = lanes
        self.data = data
        self._cache = {}
        self._postings = {}

    def bill(self, start, end):
        if (start, end) not in self._cache:
            rows = self.data.primary[start:end]
            if rows not in self._postings:
                batch = Instance(rows, self.data.fixed)
                run = sweep(batch, (len(batch.fixed),))
                self._postings[rows] = Cost(sum(run.primary), sum(run.fixed), run.hit is not None)
            self._cache[start, end] = self._postings[rows]
        return self._cache[start, end]

    def cost(self, cuts):
        spans = tuple(self.lanes.spans(cuts))
        owners, fixed = 0, 0
        for start, end in spans:
            a, b, hit = self.bill(start, end)
            owners += a
            fixed += b
            if hit:
                return Cost(owners, fixed, True)
        return Cost(owners, fixed, False)

    def optimum(self):
        n = self.lanes.n
        best = [0] * (n + 1)
        next_cut = [n] * n
        for i in range(n - 1, -1, -1):
            choices = []
            for j in range(i + 1, self.lanes.last(i) + 1):
                price = self.bill(i, j)
                choices.append((price.total + (0 if price.supported else best[j]), j))
            best[i], next_cut[i] = min(choices)
        i = 0
        cuts = []
        while i < n:
            i = next_cut[i]
            cuts.append(i)
        return best[0], tuple(cuts)


def direct(lanes, data, cuts):
    """Independent set-based walk without cursor heads or lower bounds."""
    owners, fixed = 0, 0
    spans = tuple(lanes.spans(cuts))
    for start, end in spans:
        rows = data.primary[start:end]
        owners += end - start
        eligible = 0
        for x in sorted(set().union(*rows)):
            if x < eligible:
                continue
            fixed += len(data.fixed)
            eligible = max(min((y for y in row if y >= x), default=inf) for row in data.fixed)
            if eligible == x:
                return Cost(owners, fixed, True)
            if eligible == inf:
                break
            owners += sum(any(x <= z < eligible for z in row) for row in rows)
    return Cost(owners, fixed, False)


def deterministic(h, k):
    if h == 1:
        return Fraction(1)
    if k == 1:
        return Fraction(4, 3)
    return min(Fraction(2), Fraction(h * (k + 1), h + k))


def random_phase(h, k):
    if h == 1:
        return Fraction(1)
    if k == 1:
        return 1 + Fraction(h - 1, 3 * h)
    return 2 - min(Fraction(1, h), Fraction(2 * k, h * (k + h - 1)))


def block_ratio(length, run, k):
    """Unit-cost parity limit with a uniform hidden run offset."""
    distinct = min(2 * run, run + length - 1)
    return Fraction(distinct * (k + length), length * (k + run))
