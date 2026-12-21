"""Finite checks for the rounding reduction in chasing.md.

The toy fractional oracle averages feasible sets. It is not a competitive
fractional solver. All movements and thresholds here are exact integers
or rational numbers.
"""
from fractions import Fraction
from itertools import combinations_with_replacement, product
from math import ceil, floor

from bench.vldb.crj.oracle.cut import Certificate


def require(condition, issue):
    if not condition:
        raise ArithmeticError(issue)


def update(level, u):
    return min(floor(u), max(level, ceil(u) - 2))


def variation(a, b):
    return sum(abs(x - y) for x, y in zip(a, b))


class Sweep:
    """Four chains of length two in order L0 L1 R0 R1."""

    def __init__(self, k):
        self.k = k
        self.width = ceil(Fraction(32, k - 1))
        self.scale = self.width + 4
        self.point = self.levels = (0,) * 8
        self.live = set()
        self.threshold = 1
        self.wraps = self.buys = self.movement = self.changes = 0

    def at(self, b):
        return {a for a, level in enumerate(self.levels)
                if level >= (b if a < 4 else self.width + 1 - b)}

    def step(self, raw):
        require(sum(raw) <= 2 + Fraction(self.k - 1, 4), "fractional cap")
        x = tuple(v for i in range(0, 8, 2) for v in sorted(raw[i:i+2], reverse=True))
        old_sorted = tuple(v for i in range(0, 8, 2)
                           for v in sorted(self.point[i:i+2], reverse=True))
        require(variation(old_sorted, x) <= variation(self.point, raw), "sorting")
        self.movement += variation(self.point, raw)
        self.point = raw
        new = tuple(update(l, self.scale * v) for l, v in zip(self.levels, x))
        self.changes += variation(self.levels, new)
        self.levels = new
        for _ in range(self.width):
            live = self.at(self.threshold)
            if len(live) <= self.k:
                break
            self.threshold += 1
            if self.threshold > self.width:
                self.threshold = 1
                self.wraps += 1
        else:
            raise ArithmeticError("no legal threshold")
        require(all(i - 1 in live for i in live if i % 2), "missing predecessor")
        self.buys += len(live - self.live)
        self.live = live
        require(self.changes <= self.scale * self.movement, "level variation")
        require(14 * self.wraps <= self.changes, "sweep charge")
        require(self.buys <= self.changes + 2 * self.k * self.wraps, "event charge")


def obligations(i, j, x, y):
    # A third token cannot be purchased by a two-slot offline solution.
    left = [2*i + r if r < 2 else None for r in range(x + 1)]
    right = [4 + 2*j + r if r < 2 else None for r in range(y + 1)]
    return set(product(left, right))


def covered(live, clauses):
    return all(a in live or b in live for a, b in clauses)


def path(rows, rules, k):
    # All subsets, including holes. Only the output must be prefix closed.
    states = [frozenset(i for i, bit in enumerate(bits) if bit)
              for bits in product((0, 1), repeat=8) if sum(bits) <= 2]
    sweep = Sweep(k)
    revealed = 0
    for i, j in rows:
        known = set()
        while True:
            x = len(sweep.live & {2*i, 2*i + 1})
            y = len(sweep.live & {4 + 2*j, 5 + 2*j})
            if rules[i, j].decided(x, y):
                break
            more = obligations(i, j, x, y)
            require(more - known, "repeated failure")
            known.update(more)
            revealed += 1
            feasible = [state for state in states if covered(state, known)]
            require(feasible, "no feasible fractional response")
            point = tuple(Fraction(sum(a in state for state in feasible), len(feasible))
                          for a in range(8))
            sweep.step(point)
            require(covered(sweep.live, known), "lost an exposed clause")
    return revealed


def scalar_checks():
    # Exact quarter-steps include points on both sides of every integer jump.
    checked = 0
    for scale in (20, 36):
        for old in range(4 * scale + 1):
            for level in range(max(0, (old + 3) // 4 - 2), old // 4 + 1):
                for new in range(4 * scale + 1):
                    after = update(level, Fraction(new, 4))
                    center = max(0, new - 4)
                    cost = 4 * abs(level - after) + abs(4 * after - center)
                    previous = abs(4 * level - max(0, old - 4))
                    require(cost <= previous + abs(old - new), "scalar potential")
                    require(new - 8 <= 4 * after <= new, "rounding band")
                    checked += 1
    return checked


def stress():
    # Alternate crowded ends of the sweep and invert each active chain.
    total = 0
    for k in (2, 3):
        sweep = Sweep(k)
        crowded = tuple(Fraction(v, 100) for v in
                        ([0, 60, 60, 60] if k == 2 else [58, 62, 58, 62]))
        for _ in range(50):
            sweep.step(crowded + (0,) * 4)
            sweep.step((0,) * 4 + crowded)
        require(sweep.wraps >= 40, "sweep stress case lost its wraps")
        total += sweep.wraps
    return total


if __name__ == "__main__":
    shapes = [Certificate.witnesses(2, hi, [(1, lo)])
              for lo, hi in combinations_with_replacement(range(3), 2)]
    cases = reveals = 0
    rows = [(0, 0), (1, 1), (0, 1), (1, 0), (0, 0)]
    for rules in product(shapes, repeat=4):
        for cap in (2, 3):
            reveals += path(rows, dict(zip(rows, rules)), cap)
            cases += 1
    print(f"{cases} streams, {reveals} failed tests, {stress()} separate stress wraps")
    print(f"{scalar_checks()} scalar transitions")
