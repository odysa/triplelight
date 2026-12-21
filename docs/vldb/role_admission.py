"""One global decoder and one shared weighted basis for irreversible wide cursors."""

from .role_costs import require
from .role_embedding import Code


class Prices:
    """The rows are independent. Their superlevel spans implement a nested family."""

    def __init__(self, bound):
        require(bound >= 0, "negative allowance")
        self.bound = bound
        self.rows = []

    def _support(self, y):
        pivots = {}
        for i, (v, _) in enumerate(self.rows):
            mask = 1 << i
            while v and v.bit_length() in pivots:
                x, m = pivots[v.bit_length()]
                v ^= x
                mask ^= m
            require(v != 0, "dependent price vector")
            pivots[v.bit_length()] = v, mask
        support = 0
        while y:
            key = y.bit_length()
            if key not in pivots:
                return 0
            v, mask = pivots[key]
            y ^= v
            support ^= mask
        return support

    def defer(self, x, cost):
        """Return True only when charging this cursor once and widening it."""
        require(cost > 0, "nonpositive cursor cost")
        y = (x << 1) | 1
        support = self._support(y)
        if not support:
            if cost > self.bound:
                return False
            self.rows.append((y, cost))
            return True
        j = min((i for i in range(len(self.rows)) if support & (1 << i)),
                key=lambda k: self.rows[k][1])
        price = self.rows[j][1] + cost
        if price > self.bound:
            return False
        self.rows[j] = y, price
        return True


class Admission:
    """Call once per attempted positive literal on a still narrow cursor."""

    def __init__(self, width, bound):
        self.code = Code(width)
        self.prices = Prices(bound)
        self.broken = False

    def visit(self, x, cost=1):
        """Return a stable code or None. On None widen and stop submitting this cursor."""
        value = self.code.encode(x)
        if value is not None:
            return value
        if self.broken or self.prices.defer(x, cost):
            return None
        value = self.code.encode(x, add=True)
        if value is None:
            self.broken = True
        return value
