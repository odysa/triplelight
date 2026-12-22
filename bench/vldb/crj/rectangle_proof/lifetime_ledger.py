"""Ordered growth ledger and common integer search for dense lifetime oracles."""
from abc import ABC, abstractmethod


class Ledger(ABC):
    """Only demand dimensions, sorted positive arrivals, and final retentions."""
    def __init__(self, m, n, points, rest=None):
        if min(m, n) < 1:
            raise ValueError("need a nonempty product")
        self.m, self.n = m, n
        self.rows, self.cols = [0]*m, [0]*n
        self.points = []
        rf, cf = [0]*m, [0]*n
        prior = (-1, -1)
        for i, j, x, y in points:
            if (not 0 <= i < m or not 0 <= j < n or (i, j) <= prior
                    or min(x, y) < 0 or x+y == 0):
                raise ValueError("need ordered positive cells")
            prior = (i, j)
            self.points.append((i, j, x+y))
            self.rows[i] += x+y
            self.cols[j] += x+y
            rf[i] += x
            cf[j] += y
        if rest is not None:
            _deduct(rf, rest[0])
            _deduct(cf, rest[1])
        self.refunds = rf, cf

    @abstractmethod
    def possible(self, limit, *, stats=None):
        """Can some partner-ordered schedule stay within limit?"""

    def exact(self, *, stats=None):
        low = sum(self.rows)-sum(map(sum, self.refunds))
        high = sum(self.rows)
        while low < high:
            pivot = (low+high)//2
            if self.possible(pivot, stats=stats):
                high = pivot
            else:
                low = pivot+1
        return low


def _deduct(fees, residue):
    for i, (total, paid) in enumerate(zip(fees, residue, strict=True)):
        if not 0 <= paid <= total:
            raise ValueError("invalid retention")
        fees[i] -= paid
