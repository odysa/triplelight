"""Certify a dynamic optimum or interval by coupling static cuts across time."""
from collections import defaultdict
from dataclasses import dataclass

from . import temporal
from .offline import _capacity


class _Choices:
    """Range additions and global maximum over active interval starts."""

    def __init__(self, n):
        self._width = 1 << (n - 1).bit_length()
        self._add = [0] * (2 * self._width)
        self._best = [(float("-inf"), 0)] * (2 * self._width)

    def _pull(self, i):
        score, start = max(self._best[2 * i], self._best[2 * i + 1])
        self._best[i] = score + self._add[i], start

    def insert(self, start, score):
        # Previous increments applied only to already inserted starts.
        i = start + self._width
        self._best[i] = score, -start
        while i > 1:
            i //= 2
            self._pull(i)

    def raise_scores(self, lo, hi, delta):
        if lo >= hi or not delta:
            return

        def visit(i, a, b):
            if lo <= a and b <= hi:
                self._add[i] += delta
                score, start = self._best[i]
                self._best[i] = score + delta, start
                return
            mid = (a + b) // 2
            if lo < mid:
                visit(2 * i, a, mid)
            if mid < hi:
                visit(2 * i + 1, mid, b)
            self._pull(i)

        visit(1, 0, self._width)

    def maximum(self):
        score, neg_start = self._best[1]
        return score, -neg_start


def price(bundles, capacity):
    """Worst split set and its value for a fixed feasible witness per position.

    A role's interval maximum, viewed as a function of start, is a
    decreasing staircase. Each arriving level removes a suffix of lower
    steps. Every step is pushed and popped at most once for that role.
    """
    if len(bundles) < 2:
        return sum(sum(need.values()) for need in bundles), ()
    active = _Choices(len(bundles))
    values = defaultdict(list)
    parents = []
    for end, need in enumerate(bundles):
        for role, level in need.items():
            if not level:
                continue
            stack = values[role]
            hi, old = end, 0
            while stack and stack[-1][1] <= level:
                at, previous = stack.pop()
                active.raise_scores(at + 1, hi, level - old)
                hi, old = at + 1, previous
            lo = stack[-1][0] + 1 if stack else 0
            active.raise_scores(lo, hi, level - old)
            stack.append((end, level))

        score, start = active.maximum() if end else (0, 0)
        parents.append(start)
        initial = score - capacity if end else 0
        active.insert(end, initial + sum(need.values()))

    marks = []
    while start:
        marks.append(start)
        start = parents[start]
    return score, tuple(reversed(marks))


@dataclass(frozen=True)
class Interval:
    lower: int
    upper: int
    cuts: int
    branches: int


def _bound(rows, options, capacity, passes, solver):
    prices = [0] * len(rows)
    low, high = 0, capacity * len(rows)
    first = None
    split = None
    for step in range(1, passes + 1):
        total, candidate = temporal.solve(rows, options, capacity, prices, step, solver)
        cost, worst = price(candidate, capacity)
        low = max(low, -(-total // step))
        high = min(high, cost)
        if low > high:
            raise ArithmeticError("holding price exceeds feasible cost")
        if low == high:
            break
        if first is None:
            first = candidate
        elif split is None:
            split = next((i for i, bundle in enumerate(candidate) if bundle != first[i]), None)
        for index in worst:
            prices[index] += 1
    return Interval(low, high, step, 0), split


def _search(rows, options, capacity, passes, branches, solver):
    current, split = _bound(rows, options, capacity, passes, solver)
    if not branches or current.lower == current.upper:
        return current
    if split is None:
        split = next((i for i, row in enumerate(options) if len(row) > 1), None)
        if split is None:
            # A single witness calendar has exact cost by the interval DP.
            return Interval(current.upper, current.upper, current.cuts, 0)
    choices = options[split]
    half = len(choices) // 2
    children = []
    remaining = branches - 1
    for side in (choices[:half], choices[half:]):
        restricted = options.copy()
        restricted[split] = side
        budget = remaining // 2 if not children else remaining
        child = _search(rows, restricted, capacity, passes, budget, solver)
        children.append(child)
        remaining -= child.branches
    return Interval(
        max(current.lower, min(c.lower for c in children)),
        min(current.upper, min(c.upper for c in children)),
        current.cuts + sum(c.cuts for c in children),
        1 + sum(c.branches for c in children),
    )


def bounds(rows, certs, capacity, *, passes=8, branches=0, solver=None):
    """None means infeasible. A nonzero gap remains a certified interval."""
    _capacity(capacity)
    if type(passes) is not int or passes < 1 or type(branches) is not int or branches < 0:
        raise ValueError("expected positive passes and nonnegative branches")
    options = [tuple((a, b) for a, b in certs[p].points if a + b <= capacity) for p in rows]
    if not all(options):
        return None
    if not rows:
        return Interval(0, 0, 0, 0)
    return _search(rows, options, capacity, passes, branches, solver)
