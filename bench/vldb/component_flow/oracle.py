"""Exact weighted oracle for negative cursor certificates.

The comparator partitions primary centers into blocks. A block needs
one fixed posting absent throughout, and pays once for every primary
list intersecting it. An unbounded last gap discharges those advances.
"""

from bisect import bisect_left, bisect_right
from math import inf


def exhaustive(instance, *, whole=False):
    """Quadratic suffix DP. Optionally insist on a whole seek endpoint."""
    x = instance.centers()
    n = len(x)
    future = [0] * (n + 1)
    for i in reversed(range(n)):
        ends = {y for y in instance.targets(x[i]) if y > x[i]}
        if not ends:
            raise ValueError("supported primary center")
        if inf in ends:
            future[i] = 1
            continue
        positions = {bisect_left(x, y) for y in ends}
        following = positions if whole else range(i + 1, max(positions) + 1)
        heads = instance.heads(x[i])
        future[i] = 1 + min(future[j] + sum(h <= x[j - 1] for h in heads) for j in following)
    return len(instance.primary) + future[0]


def horizons(x, postings):
    """Record gap starts once per fixed-list element, then propagate
    exclusive upper ranks. N+1 distinguishes a known infinite suffix.
    """
    n = len(x)
    ends = [0] * n
    for row in postings:
        i = 0
        for key in row:
            j = bisect_left(x, key)
            if i < j:
                ends[i] = max(ends[i], j)
            i = bisect_right(x, key)
        if i < n:
            ends[i] = n + 1
    best = 0
    for i, end in enumerate(ends):
        best = max(best, end)
        if best <= i:
            raise ValueError("supported primary center")
        ends[i] = best
    return ends


class RangeMin:
    """Lazy range addition and minimum. Unfilled ranks have infinite cost."""

    def __init__(self, size):
        self.width = 1 << (size - 1).bit_length()
        self.added = [0] * (2 * self.width)
        self.cost = [inf] * (2 * self.width)

    def put(self, index, value):
        # Every earlier range update started strictly to the right of a
        # newly installed rank. No lazy increment applies at this point.
        t = index + self.width
        self.cost[t] = value
        while t := t // 2:
            if self.added[t]:
                raise ValueError("unexpected lazy increment over a new rank")
            self.cost[t] = min(self.cost[2 * t], self.cost[2 * t + 1])

    def interval(self, a, b, increment=False):
        def visit(t, lo, hi):
            if b <= lo or hi <= a:
                return inf
            if a <= lo and hi <= b:
                if increment:
                    self.cost[t] += 1
                    self.added[t] += 1
                return self.cost[t]
            mid = (lo + hi) // 2
            v = min(visit(2 * t, lo, mid), visit(2 * t + 1, mid, hi)) + self.added[t]
            if increment:
                self.cost[t] = min(self.cost[2 * t], self.cost[2 * t + 1]) + self.added[t]
            return v

        return visit(1, 0, self.width)


def optimum(instance):
    """Each occurrence contributes one range increment, without
    expanding the Cartesian product of centers and fixed postings.
    """
    x = instance.centers()
    n = len(x)
    ends = horizons(x, instance.fixed)
    owners = {value: [] for value in x}
    for i, row in enumerate(instance.primary):
        for value in row:
            owners[value].append(i)
    next_rank = [n] * len(instance.primary)
    tree = RangeMin(n + 1)
    tree.put(n, 0)
    best = 0
    for i in reversed(range(n)):
        for j in owners[x[i]]:
            tree.interval(i + 1, next_rank[j] + 1, True)
            next_rank[j] = i
        best = 1 if ends[i] == n + 1 else 1 + tree.interval(i + 1, ends[i] + 1)
        tree.put(i, best)
    return len(instance.primary) + best
