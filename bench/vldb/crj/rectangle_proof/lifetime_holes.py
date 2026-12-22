"""Implicit terminal rank map for a dense ordered product minus a partial matching."""
from .lifetime_layers import Layers, Price


class _Border:
    """One coordinate varies in a half-open interval with at most one hole."""
    def __init__(self, axis, limit, fixed, omission):
        self._axis, self._limit, self._fixed = axis, limit, fixed
        self._gap = limit if omission is None else min(omission, limit)

    def __len__(self):
        return self._limit-int(self._gap < self._limit)

    def start(self, i):
        """First rank whose varying coordinate is at least i, or the length."""
        return i-int(i > self._gap)

    def __getitem__(self, k):
        if not 0 <= k < len(self):
            raise IndexError(k)
        position = k+int(k >= self._gap)
        if self._axis:
            return self._fixed, position
        return position, self._fixed


class Holes:
    """Rows and columns must both have at least two positions."""
    def __init__(self, m, n, omitted):
        if min(m, n) < 2:
            raise ValueError("need at least two rows and columns")
        self.m, self.n = m, n
        self._missing, self._inverse = {}, {}
        for i, j in omitted:
            if (not 0 <= i < m or not 0 <= j < n or
                    i in self._missing or j in self._inverse):
                raise ValueError("omissions must be a partial matching")
            self._missing[i], self._inverse[j] = j, i

        # A terminal can finish two clocks. Assign each distinct event once.
        row, col = self._inverse.get(n-1), self._missing.get(m-1)
        main = _Border(0, m, n-1, row)
        other = _Border(1, n-1, m-1, col)
        extra = set()
        if row is not None and row < m-1:
            extra.add((row, n-2))
        if col is not None and col < n-1:
            extra.add((m-2, col))
        self._bits = {p: i for i, p in enumerate(sorted(extra), 2)}
        self.parts = (main, other)+tuple((p,) for p in self._bits)

    def _position(self, axis, owner):
        if not 0 <= owner < (self.n if axis else self.m):
            raise ValueError("unknown owner")
        if axis:
            i = self.m-1-int(self._inverse.get(owner) == self.m-1)
            j = owner
        else:
            i = owner
            j = self.n-1-int(self._missing.get(owner) == self.n-1)
        if j == self.n-1:
            return 0, self.parts[0].start(i)
        if i == self.m-1:
            return 1, self.parts[1].start(j)
        return self._bits[i, j], 0

    def reaches(self, a, b):
        """Precedence between two real cells, including the cell itself."""
        i, j = a
        u, v = b
        return i <= u and j <= v and not (
            u == i+1 and v == j+1 and self._missing.get(i) == v and self._missing.get(u) == j)

    def ranks(self, cell):
        i, j = cell
        if not 0 <= i < self.m or not 0 <= j < self.n or self._missing.get(i) == j:
            raise ValueError("expected a real trigger")
        first, second = self.parts[:2]
        a, b = first.start(i), second.start(j)
        if a < len(first) and not self.reaches(cell, first[a]):
            a += 1
        if b < len(second) and not self.reaches(cell, second[b]):
            b += 1
        started = sum(1 << bit for bit, (p,) in enumerate(self.parts[2:])
                      if self.reaches(cell, p))
        return a, b, started

    def _price(self, item):
        if (not item.triggers or not isinstance(item.size, int) or
                not isinstance(item.keep, int) or item.size <= 0 or
                not 0 <= item.keep <= item.size):
            raise ValueError("expected valid prices and at least one trigger")
        ends, wait = [-1, -1], 0
        for axis, owners in enumerate((item.rows, item.cols)):
            for v in owners:
                s, rank = self._position(axis, v)
                if s < 2:
                    ends[s] = max(ends[s], rank)
                else:
                    wait |= 1 << (s-2)

        row, col, started = len(self.parts[0]), len(self.parts[1]), 0
        for cell in item.triggers:
            a, b, mask = self.ranks(cell)
            if a > ends[0] and b > ends[1] and not mask & wait:
                raise ValueError("a trigger need not precede any owner")
            row = min(row, a)
            col = min(col, b)
            started |= mask
        return Price(item.size, item.size-item.keep, row, col, started, *ends, wait)

    def prices(self, objects):
        return Layers(len(self.parts[0]), len(self.parts[1]), len(self.parts)-2,
                      (self._price(item) for item in objects))

    def terminals(self, word):
        positions = [0]*len(self.parts)
        for side in word:
            yield self.parts[side][positions[side]]
            positions[side] += 1
        if any(len(arm) != done for arm, done in zip(self.parts, positions, strict=True)):
            raise ValueError("incomplete release word")

    def expand(self, word):
        """Emit each real event once, in topological order within each new downset."""
        cursor = [0]*self.m
        first = 0
        for u, v in self.terminals(word):
            for i in range(first, u+1):
                limit = v+1
                if v and i == u-1 and self._missing.get(i) == v and self._missing.get(u) == v-1:
                    limit = v-1
                while cursor[i] < limit:
                    j = cursor[i]
                    cursor[i] += 1
                    if j != self._missing.get(i):
                        yield i, j
                if cursor[i] == self._missing.get(i):
                    cursor[i] += 1
            while first < self.m and cursor[first] == self.n:
                first += 1
        if first != self.m:
            raise ArithmeticError("missing real cells")
