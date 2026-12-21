"""Shared strictly increasing lifts for bipartite verdict staircases, without unit grids."""

from bisect import bisect_left, bisect_right
from collections import defaultdict, deque
from dataclasses import dataclass


@dataclass(frozen=True)
class Lift:
    """Observed jumps of a monotone displacement. Reverse axes use reflected coordinates."""

    short: int
    slack: int
    reverse: bool
    jumps: tuple

    def __call__(self, position):
        if type(position) is not int or not 0 <= position <= self.short:
            raise ValueError("invalid reduced depth")
        a = self.short-position if self.reverse else position
        i = bisect_right(self.jumps, (a, self.slack))
        delta = self.jumps[i-1][1] if i else 0
        return position + (self.slack-delta if self.reverse else delta)


class _Remaining:
    """Remove each pending dominated threshold once, using suffix range minima."""

    def __init__(self, points, slack):
        self.points = sorted(points)
        self.sentinel = slack + 1
        self.width = 1 << (len(points)-1).bit_length() if points else 1
        w = self.width
        self.tree = [self.sentinel] * (2*w)
        for i, (_, t) in enumerate(self.points):
            self.tree[w+i] = t
        for i in reversed(range(1, w)):
            self.tree[i] = min(self.tree[2*i], self.tree[2*i+1])

    def covered(self, a, t):
        first = bisect_left(self.points, (a, 0))

        def visit(i, lo, hi):
            if hi <= first or self.tree[i] > t:
                return
            if i >= self.width:
                self.tree[i] = self.sentinel
                yield self.points[lo]
                return
            mid = (lo+hi)//2
            yield from visit(2*i, lo, mid)
            yield from visit(2*i+1, mid, hi)
            self.tree[i] = min(self.tree[2*i], self.tree[2*i+1])

        yield from visit(1, 0, self.width)


class _Network:
    def __init__(self, axes):
        self.axes = axes
        self.points = {axis: set() for axis in axes}
        self.next = defaultdict(list)

    def bit(self, axis, a, r):
        """Forward means lift(a) >= r. Reverse means lift(a) < r."""
        m, n = self.axes[axis]
        if not 0 <= a <= m:
            raise ValueError("reduced corner outside tape")
        t = r-a
        if axis[0]:
            a, t = m-a, n-m+1-t
        if t <= 0:
            return True
        if t > n-m:
            return False
        self.points[axis].add((a, t))
        return axis, a, t

    def demand(self, i, j, raw, reduced):
        left, right = (0, i), (1, j)
        for bounds, cert in ((1, raw), (0, reduced)):
            if (cert.points[-1][0] > self.axes[left][bounds] or
                    cert.points[0][1] > self.axes[right][bounds]):
                raise ValueError("verdict outside tape")
        for a, b in reduced.points:
            for r, s in raw.clauses():
                self.next[self.bit(right, b, s)].append(self.bit(left, a, r))
        for a, b in reduced.clauses():
            for r, s in raw.points:
                self.next[self.bit(left, a-1, r)].append(self.bit(right, b-1, s))

    def window(self, axis, a, lo, hi):
        _, n = self.axes[axis]
        if not 0 <= lo <= hi <= n:
            raise ValueError("invalid raw interval")
        lower = self.bit(axis, a, lo)
        upper = self.bit(axis, a, hi+1)
        yes, no = (upper, lower) if axis[0] else (lower, upper)
        self.next[True].append(yes)
        self.next[no].append(False)

    def solve(self):
        pending = {axis: _Remaining(self.points[axis], n-m)
                   for axis, (m, n) in self.axes.items()}
        active = set()
        queue = deque([True])
        while queue:
            node = queue.popleft()
            if node is False:
                return None
            if node in active:
                continue
            active.add(node)
            queue.extend(self.next[node])
            if node is not True:
                axis, a, t = node
                queue.extend((axis, u, v) for u, v in pending[axis].covered(a, t))
        lifts = {}
        for axis, (m, n) in self.axes.items():
            jumps = []
            for a, t in pending[axis].points:
                if (axis, a, t) in active and (not jumps or t > jumps[-1][1]):
                    if jumps and jumps[-1][0] == a:
                        jumps.pop()
                    jumps.append((a, t))
            lifts[axis] = Lift(m, n-m, bool(axis[0]), tuple(jumps))
        return lifts


def strict_lifts(axes, demands, windows=()):
    """Return the least forward and greatest reverse maps simultaneously, or None.

    axes[(side, root)] = (reduced length, original length), side 0 forward or 1 reverse.
    Each demand is (left root, right root, original Certificate, reduced Certificate).
    Both certificates describe decision availability for the same eventual answer.
    A window is (axis, reduced coordinate, inclusive raw minimum, inclusive raw maximum).
    """
    for (side, _), (m, n) in axes.items():
        if side not in (0, 1) or any(type(x) is not int or x < 0 for x in (m, n)):
            raise ValueError("invalid axis")
        if n < m:
            return None
    network = _Network(axes)
    for job in demands:
        network.demand(*job)
    for condition in windows:
        network.window(*condition)
    return network.solve()
