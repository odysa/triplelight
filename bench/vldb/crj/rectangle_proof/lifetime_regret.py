"""Worst additive cost of any fixed order on arbitrary uncertain charged pairs."""
from itertools import accumulate

from .lifetime_shared import Shared


class _Trace:
    """Exact release prices and same-word tests for adding another failed pair."""
    def __init__(self, model, word, split):
        rows = [k for k, ch in enumerate(word) if ch == "r"]
        cols = [k for k, ch in enumerate(word) if ch == "c"]
        delta = [0]*(len(word)+1)
        for item in model.known:
            a, b, r, c = item.corners(len(rows), len(cols))
            start = min(rows[a], cols[b])
            end = max(rows[r] if r >= 0 else -1, cols[c] if c >= 0 else -1)
            delta[start] += item.size
            delta[end+1] -= item.size-item.keep
        self.first = []
        for idx, (i, j, weight) in enumerate(model.cells):
            begin, end = sorted((rows[i], cols[j]))
            delta[begin] += weight
            delta[end+1] -= weight
            if split[idx]:
                delta[begin] += weight
                delta[begin+1] -= weight
            self.first.append(begin)
        self.price = list(accumulate(delta[:-1]))
        self.peak = max(self.price)


class Regret:
    """Sparse row and column scenarios. Cells are sorted triples (row, column, fee)."""
    def __init__(self, m, n, cells, known=()):
        self.m, self.n = m, n
        self.known, self.cells = tuple(known), tuple(cells)
        self.rows = [[] for _ in range(m)]
        self.cols = [[] for _ in range(n)]
        last = (-1, -1)
        for idx, (i, j, weight) in enumerate(self.cells):
            if (not 0 <= i < m or not 0 <= j < n or (i, j) <= last
                    or not isinstance(weight, int) or weight < 1):
                raise ValueError("need ordered distinct cells of positive integer weight")
            self.rows[i].append(idx)
            self.cols[j].append(idx)
            last = (i, j)
        base = self._optimum(bytearray(len(self.cells)))
        self.base = base.peak
        self.resolved = 0
        self.open_row = self._charges(self.rows, base)
        self.open_col = self._charges(self.cols, base)

    def _optimum(self, split):
        def fees():
            for k, (i, j, weight) in enumerate(self.cells):
                extra = weight if split[k] else 0
                yield i, j, weight, extra, extra

        obj = Shared(self.m, self.n, self.known, directions=fees())
        value = obj.exact()
        trace = _Trace(self, obj.word(value), split)
        if trace.peak != value:
            raise ArithmeticError("witness does not attain the optimum")
        return trace

    def _charges(self, strips, base):
        split = bytearray(len(self.cells))
        fees = [0]*len(self.cells)
        added = [0]*(self.m+self.n)
        for strip in strips:
            trace = base
            touched = []
            for idx in reversed(strip):
                weight = self.cells[idx][2]
                split[idx] = 1
                step = trace.first[idx]
                added[step] += weight
                touched.append(step)
                before = trace.peak
                if trace.price[step]+added[step] > before:
                    trace = self._optimum(split)
                    self.resolved += 1
                    for at in touched:
                        added[at] = 0
                    touched.clear()
                fees[idx] = weight-(trace.peak-before)
            for at in touched:
                added[at] = 0
            for idx in strip:
                split[idx] = 0
        return fees

    def optimal(self):
        """Exact minimum additive regret and an executable release word."""
        directions = ((*cell, x, y) for cell, x, y in
                      zip(self.cells, self.open_row, self.open_col, strict=True))
        obj = Shared(self.m, self.n, self.known, directions=directions)
        price = obj.exact()
        return price-self.base, obj.word(price)

    def score(self, word):
        """Worst excess paid by this word and one split set witnessing the excess."""
        trace = _Trace(self, word, bytearray(len(self.cells)))
        trial = trace.price[:]
        for k, at in enumerate(trace.first):
            trial[at] += self.open_row[k] if word[at] == "r" else self.open_col[k]
        high = max(trial)
        peak = trial.index(high)
        return high-self.base, tuple(k for k, at in enumerate(trace.first) if at == peak)
