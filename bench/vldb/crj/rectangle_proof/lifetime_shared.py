"""Dense ordered products with allocations shared by multiple role clocks."""
from dataclasses import dataclass

from .lifetime_monge import _Range


@dataclass(frozen=True)
class Allocation:
    """Buy on first incident cell. Refund once after all named clocks retire."""
    size: int
    keep: int
    triggers: tuple
    rows: tuple = ()
    cols: tuple = ()

    def corners(self, m, n):
        if (not isinstance(self.size, int) or not isinstance(self.keep, int)
                or not 0 <= self.keep <= self.size or self.size == 0 or not self.triggers):
            raise ValueError("need positive size, valid retention and at least one trigger")
        if (any(not 0 <= i < m for i in self.rows) or
                any(not 0 <= j < n for j in self.cols)):
            raise ValueError("invalid owner")
        r, c = max(self.rows, default=-1), max(self.cols, default=-1)
        a, b = m, n
        for i, j in self.triggers:
            if not (0 <= i < m and 0 <= j < n):
                raise ValueError("invalid trigger")
            if i > r and j > c:
                raise ValueError("trigger may arrive after retirement")
            a, b = min(i, a), min(j, b)
        return a, b, r, c


class Shared:
    """Odd leaves bill before refunds. Optional pair charges depend on first direction."""
    def __init__(self, m, n, objects, *, directions=()):
        if m < 1 or n < 1:
            raise ValueError("need nonempty axes")
        self.m, self.n = m, n
        self._open = [[] for _ in range(m)]
        self._close = [[] for _ in range(m)]
        self._columns = [0]*(2*n)
        self._offset = [0]*m
        self._total = self._kept = 0
        for item in objects:
            a, b, r, c = item.corners(m, n)
            self._total += item.size
            self._kept += item.keep
            self._columns[2*b] += item.size
            self._open[a].append((2*b+1, item.size))
            refund = item.size-item.keep
            if refund and r < 0:
                self._columns[2*c+1] -= refund
            elif refund:
                self._close[r].append((2*c+2, refund))
        for i, j, weight, row, col in directions:
            self._direction(i, j, weight, row, col)

    def _direction(self, i, j, weight, row, col):
        """An open pair holds weight. Its first release adds a one-move surcharge."""
        if (not 0 <= i < self.m or not 0 <= j < self.n or
                not all(isinstance(x, int) and 0 <= x <= weight for x in (weight, row, col))):
            raise ValueError("invalid pair or surcharge")
        self._total += weight+max(row, col)
        self._columns[2*j] += weight+col
        self._columns[2*j+1] -= col
        self._open[i].append((2*j+1, weight+row))
        # Post-release drop is row before column j, col on its trial, weight thereafter.
        self._offset[i] += row
        if col != row:
            self._close[i].append((2*j+1, col-row))
        if weight != col:
            self._close[i].append((2*j+2, weight-col))

    def _sweep(self, limit, cuts, stats):
        if limit < 0:
            return False
        tree = _Range(self._columns, [0]*(2*self.n))
        free = limit
        edge = tree.extend(0, free)
        completed = buys = drops = 0
        for opens, closes, drop in zip(self._open, self._close, self._offset, strict=True):
            for rank, amount in opens:
                free -= amount
                tree.suffix(rank, -amount)
                buys += 1
            rank = tree.cross(edge, free)
            if rank < 0:
                break
            if rank % 2 or edge % 2:
                raise ArithmeticError("unsettled crossing")
            if cuts is not None:
                cuts.append(rank//2)
            free += drop
            for start, amount in closes:
                tree.suffix(start, -amount)
                drops += 1
            edge = tree.extend(rank, free)
            completed += 1
        if stats is not None:
            stats.update(decisions=1, leaves=2*self.n+1, completed=completed,
                         buys=buys, refunds=drops, probes=tree.probes, changes=tree.changes)
        return completed == self.m and edge == 2*self.n

    def possible(self, limit, *, stats=None):
        return self._sweep(limit, None, stats)

    def exact(self, *, stats=None):
        low, high = self._kept, self._total
        while low < high:
            pivot = (low+high)//2
            if self.possible(pivot, stats=stats):
                high = pivot
            else:
                low = pivot+1
        return low

    def word(self, limit, *, stats=None):
        """Choose the latest feasible crossings simultaneously or reject."""
        cuts = []
        if not self._sweep(limit, cuts, stats):
            return None
        for i in range(self.m-2, -1, -1):
            cuts[i] = min(cuts[i], cuts[i+1])
        start = 0
        parts = []
        for end in cuts:
            parts.append("c"*(end-start)+"r")
            start = end
        return "".join(parts)+"c"*(self.n-start)
