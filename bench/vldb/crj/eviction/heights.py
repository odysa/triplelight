"""Serve hidden monotone prefix requests by sweeping integer thresholds.

The allocator sees only the current unresolved pair and its live prefix
lengths. Heights are counters, never copies of evicted traversal events.
"""
from bisect import bisect_left
from dataclasses import dataclass
from fractions import Fraction

from .schedule import Prefixes


@dataclass(frozen=True)
class Budget:
    online: int
    offline: int

    def __post_init__(self):
        if (type(self.offline) is not int or type(self.online) is not int
                or not 0 < self.offline < self.online):
            raise ValueError("need strictly more live records than the positive comparison cap")

    @property
    def width(self):
        # Smallest m with floor(h*(m+2)/m) <= k.
        return 1 + 2 * self.offline // (self.online + 1 - self.offline)

    @property
    def mass(self):
        return self.offline * (self.width + 2)

    @property
    def retry_limit(self):
        return self.mass * (self.width + 1)

    @property
    def shrink(self):
        return self.mass // self.width + 1

    @property
    def factor(self):
        m = self.width
        return m * (m + 2) * (1 + Fraction(2 * (self.online - 2), self.shrink + 2))


@dataclass
class Charges:
    served: int = 0
    refused: bool = False
    events: int = 0
    backtracks: int = 0
    peak: int = 0
    repairs: int = 0
    decrements: int = 0
    switches: int = 0
    counters: int = 0
    idle: int = 0


class _Side:
    """Sorted heights per root, stored negated for binary search."""

    def __init__(self, width):
        self._levels = {}
        # _above[t] counts tokens of height at least t. Index zero is unused.
        self._above = [0] * (width + 2)

    def count(self, threshold):
        return self._above[threshold]

    def raise_next(self, root, length):
        levels = self._levels.setdefault(root, [])
        if length == len(levels):
            levels.append(0)
        # The first level of the same height gives exactly the sorted result.
        value = levels[length]
        index = bisect_left(levels, value, 0, length)
        levels[index] = value - 1
        self._above[1 - value] += 1
        return 1 - value

    def lower(self):
        removed = self._above[1]
        self._above[1:] = self._above[2:] + [0]
        self._levels = {r: [v + 1 for v in values if v < -1]
                        for r, values in self._levels.items() if values[0] < -1}
        return removed

    def prefixes(self, threshold):
        return {r: bisect_left(v, 1 - threshold) for r, v in self._levels.items() if v[0] <= -threshold}


class _Sweep:
    def __init__(self, budget):
        self.budget = budget
        self.left = _Side(budget.width)
        self.right = _Side(budget.width)
        self.step = 1
        self.t = 1
        self.mass = 0

    def _reverse(self):
        return self.budget.width + 1 - self.t

    def _fits(self):
        return self.left.count(self.t) + self.right.count(self._reverse()) <= self.budget.online

    def repair(self, s, t, live, stats):
        x, y = live.lengths(s, t)
        l = self.left.raise_next(s, x)
        r = self.right.raise_next(t, y)
        self.mass += 2
        stats.repairs += 1
        stats.counters = max(stats.counters, self.left.count(1) + self.right.count(1))
        old = self.t
        down = self.mass > self.budget.mass
        if down:
            self.mass -= self.left.lower() + self.right.lower()
            self.step *= -1
            self.t = 1 if self.step > 0 else self.budget.width
            stats.decrements += 1
        # Between decrements every rejected threshold stays infeasible.
        while not self._fits():
            self.t += self.step
            if not 1 <= self.t <= self.budget.width:
                raise ArithmeticError("no threshold fits")
        stats.switches += self.t != old
        if down or self.t != old:
            live.replace((self.left.prefixes(self.t), self.right.prefixes(self._reverse())))
        else:
            live.pair((s, x + int(l == self.t)), (t, y + int(r == self._reverse())))
        return (x, y) != live.lengths(s, t)


def serve(rows, capacity, comparison, test, resize):
    """Answer in order or discard speculative output on a proved obstruction."""
    budget = Budget(capacity, comparison)
    sweep = _Sweep(budget)
    stats = Charges()
    live = Prefixes(resize, stats)
    answers = []
    for s, t in rows:
        deadline = stats.repairs + budget.retry_limit
        verdict = test(s, t, *live.lengths(s, t))
        while verdict is None:
            if stats.repairs == deadline:
                stats.refused = True
                return None, stats
            # With both lengths unchanged the deterministic verdict is unchanged.
            if sweep.repair(s, t, live, stats):
                verdict = test(s, t, *live.lengths(s, t))
            else:
                stats.idle += 1
        answers.append(verdict)
        stats.served += 1
    return answers, stats


def replay(rows, certificates, capacity, comparison):
    def test(s, t, x, y):
        return True if certificates[s, t].decided(x, y) else None

    return serve(rows, capacity, comparison, test, lambda *_: None)[1]
