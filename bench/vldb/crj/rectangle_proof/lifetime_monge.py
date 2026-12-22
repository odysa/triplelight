"""Bottleneck paths through dense lifetime charges with sparse overlap updates."""
from copy import copy

from .lifetime_ledger import Ledger


class _Range:
    """Column minima for entering a row and maxima for advancing within it."""
    def __init__(self, fees, refunds):
        self.n = len(fees)+1
        size = 4*self.n
        self.lo = [0]*size
        self.hi = [0]*size
        self.shift = [0]*size
        self.probes = self.changes = 0
        self._build(1, 0, self.n, 0, fees, refunds)

    def _build(self, k, a, b, prior, fees, refunds):
        if b-a == 1:
            if a:
                self.hi[k] = prior+fees[a-1]
                self.lo[k] = self.hi[k]-refunds[a-1]
            return self.lo[k]
        mid = (a+b)//2
        left = self._build(2*k, a, mid, prior, fees, refunds)
        right = self._build(2*k+1, mid, b, left, fees, refunds)
        self._pull(k)
        return right

    def _pull(self, k):
        self.lo[k] = min(self.lo[2*k], self.lo[2*k+1])+self.shift[k]
        self.hi[k] = max(self.hi[2*k], self.hi[2*k+1])+self.shift[k]

    def suffix(self, start, delta):
        """Add to every column at or beyond the first use of this ledger point."""
        def apply(k):
            self.changes += 1
            self.shift[k] += delta
            self.lo[k] += delta
            self.hi[k] += delta

        k, a, b = 1, 0, self.n
        while a != start:
            mid = (a+b)//2
            k *= 2
            if start < mid:
                apply(k+1)
                b = mid
            else:
                a = mid
                k += 1
        apply(k)
        while k > 1:
            k //= 2
            self._pull(k)
            self.changes += 1

    def _last(self, k, a, b, stop, cap):
        self.probes += 1
        if a > stop or self.lo[k] > cap:
            return -1
        if b-a == 1:
            return a
        mid, cap = (a+b)//2, cap-self.shift[k]
        last = self._last(2*k+1, mid, b, stop, cap)
        return last if last >= 0 else self._last(2*k, a, mid, stop, cap)

    def _block(self, k, a, b, start, cap):
        self.probes += 1
        if b <= start or self.hi[k] <= cap:
            return self.n
        if b-a == 1:
            return a
        mid, cap = (a+b)//2, cap-self.shift[k]
        first = self._block(2*k, a, mid, start, cap)
        return first if first < self.n else self._block(2*k+1, mid, b, start, cap)

    def cross(self, prior, cap):
        return self._last(1, 0, self.n, prior, cap)

    def extend(self, start, cap):
        return self._block(1, 0, self.n, start+1, cap)-1


class Monge(Ledger):
    """One farthest reachable position per row. No expanded grid or boundary tiling."""
    def _sweep(self, limit, cuts, stats):
        if limit < 0:
            return False
        rows, cols = self.refunds
        tree = _Range(self.cols, cols)
        free = limit
        prior = tree.extend(0, free)
        k = retreats = recovered = completed = 0
        for i, charge in enumerate(self.rows):
            free -= charge
            while k < len(self.points) and self.points[k][0] == i:
                _, j, delta = self.points[k]
                tree.suffix(j+1, -delta)
                k += 1
            x = tree.cross(prior, free)
            if x < 0:
                break
            if cuts is not None:
                cuts.append(x)
            free += rows[i]
            end = tree.extend(x, free)
            if x < prior:
                retreats += 1
                recovered += int(end > x)
            prior = end
            completed += 1
        if stats is not None:
            stats.update(decisions=1, built=2*self.n+1, advances=completed+1,
                         crossings=min(self.m, completed+1), updates=k, probes=tree.probes,
                         changes=tree.changes, retreats=retreats, recovered=recovered)
        return completed == self.m and prior == self.n

    def possible(self, limit, *, stats=None):
        return self._sweep(limit, None, stats)

    def _rightmost(self, limit, stats):
        cuts = []
        if not self._sweep(limit, cuts, stats):
            return None
        for i in range(len(cuts)-2, -1, -1):
            cuts[i] = min(cuts[i], cuts[i+1])
        return cuts

    def word(self, limit, *, stats=None):
        """A feasible word maximizing prior columns at every row. None below optimum."""
        cuts = self._rightmost(limit, stats)
        if cuts is None:
            return None
        parts, lo = [], 0
        for hi in cuts:
            parts.append("c"*(hi-lo)+"r")
            lo = hi
        parts.append("c"*(self.n-lo))
        return "".join(parts)

    def _transpose(self):
        other = copy(self)
        other.m, other.n = self.n, self.m
        other.rows, other.cols = self.cols, self.rows
        other.refunds = self.refunds[::-1]
        groups = [[] for _ in range(self.n)]
        for i, j, fee in self.points:
            groups[j].append((j, i, fee))
        other.points = [point for group in groups for point in group]
        return other

    def bounds(self, limit):
        """Fewest and most completed columns before each nonfinal actual row release."""
        latest = self._rightmost(limit, None)
        if latest is None:
            return None
        opposite = self._transpose()._rightmost(limit, None)
        result = []
        lo = 0
        for i in range(self.m-1):
            while lo < self.n-1 and opposite[lo] <= i:
                lo += 1
            result.append((lo, min(latest[i], self.n-1)))
        return result
