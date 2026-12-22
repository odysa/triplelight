"""Monge threshold sweeps for two terminal chains and exceptional terminals."""
from dataclasses import dataclass

from .lifetime_monge import _Range


@dataclass(frozen=True)
class Price:
    """Earliest trigger coordinates and final owner coordinates."""
    size: int
    refund: int
    row: int
    col: int
    start: int
    last_row: int
    last_col: int
    wait: int


class _Layer:
    """Settle one exceptional subset, possibly withholding one incoming refund."""
    def __init__(self, shape, subset, before):
        self._opened = [[] for _ in range(shape.m)]
        self._finished = [[] for _ in range(shape.m)]
        self._width = shape.n
        left, fees = 0, [0]*(2*shape.n)
        for p in shape.prices:
            if p.start & subset:
                left += p.size
            else:
                if p.col < shape.n:
                    fees[2*p.col] += p.size
                if p.row < shape.m:
                    self._opened[p.row].append((p.col, p.size))
            if not p.refund or p.wait & ~before:
                continue
            if p.last_row >= 0:
                self._finished[p.last_row].append((p.last_col, p.refund))
            elif p.last_col >= 0:
                fees[2*p.last_col+1] -= p.refund
            else:
                left -= p.refund
        self._bias = left
        self.tree = _Range(fees, [0]*len(fees))

    def buy(self, i):
        for j, cost in self._opened[i]:
            self._bias += cost
            if j < self._width:
                self.tree.suffix(2*j+1, -cost)

    def drop(self, i):
        for j, amount in self._finished[i]:
            self.tree.suffix(2*j+2, -amount)

    def enter(self, previous, limit):
        if previous < 0:
            return -1
        hit = self.tree.cross(2*previous, limit-self._bias)
        if hit >= 0 and hit % 2:
            raise ArithmeticError("unsettled crossing")
        return hit//2

    def finish(self, start, limit):
        if start < 0:
            return -1
        end = self.tree.extend(2*start, limit-self._bias)
        if end % 2:
            raise ArithmeticError("unsettled exit")
        return end//2

    def record(self, stats):
        stats.update(trees=1, probes=self.tree.probes, changes=self.tree.changes)


class Layers:
    """A decision uses all subsets of the exceptional terminals."""
    def __init__(self, m, n, exceptions, prices):
        records = tuple(prices)
        self._lengths = m, n
        rows = sorted({i for p in records for i in (p.row, p.last_row) if 0 <= i < m})
        cols = sorted({j for p in records for j in (p.col, p.last_col) if 0 <= j < n})
        self._positions = rows, cols
        self.m, self.n = len(rows), len(cols)
        a = {u: i for i, u in enumerate(rows)}
        b = {v: j for j, v in enumerate(cols)}
        self._count = 1 << exceptions
        self.prices = tuple(Price(p.size, p.refund, a.get(p.row, self.m),
                                  b.get(p.col, self.n), p.start,
                                  a.get(p.last_row, -1), b.get(p.last_col, -1), p.wait)
                            for p in records)

    def _run(self, limit, trace, stats):
        if limit < 0:
            return False
        front = []
        for subset in range(self._count):
            main = _Layer(self, subset, subset)
            arrivals = {bit: _Layer(self, subset, subset ^ (1 << bit))
                        for bit in range(subset.bit_length()) if subset >> bit & 1}
            current = []
            for i in range(self.m+1):
                ingress, via = -1, 0
                if i:
                    main.buy(i-1)
                    ingress = main.enter(current[-1], limit)
                    main.drop(i-1)
                elif not subset:
                    ingress = 0
                for bit, layer in arrivals.items():
                    if i:
                        layer.buy(i-1)
                        layer.drop(i-1)
                    prior = front[subset ^ (1 << bit)][i]
                    reach = layer.enter(prior, limit)
                    if reach > ingress:
                        ingress, via = reach, bit+2
                current.append(main.finish(ingress, limit))
                if trace is not None:
                    trace[subset, i] = via, ingress
            front.append(current)
            if stats is not None:
                main.record(stats)
                for layer in arrivals.values():
                    layer.record(stats)
        return front[-1][-1] == self.n

    def possible(self, limit, *, stats=None):
        return self._run(limit, None, stats)

    def exact(self):
        low = sum(p.size-p.refund for p in self.prices)
        high = sum(p.size for p in self.prices)
        while low < high:
            middle = (low+high)//2
            if self.possible(middle):
                high = middle
            else:
                low = middle+1
        return low

    def _packed(self, limit, stats):
        """Symbols 0 and 1 for the main chains, 2 and up for individual exceptions."""
        trace = {}
        if not self._run(limit, trace, stats):
            return None
        subset, i, j = self._count-1, self.m, self.n
        reversed_word = []
        while i or subset:
            via, ingress = trace[subset, i]
            stop = min(j, ingress)
            reversed_word.extend([1]*(j-stop))
            reversed_word.append(via)
            if via:
                subset ^= 1 << (via-2)
            else:
                i -= 1
            j = stop
        reversed_word.extend([1]*j)
        return tuple(reversed(reversed_word))

    def runs(self, limit, *, stats=None):
        """Attach unpriced predecessors to the next retained letter on each chain."""
        path = self._packed(limit, stats)
        if path is None:
            return None
        lead, done = [0, 0], [0, 0]
        runs = []
        for side in path:
            if side >= 2:
                runs.append((side, 1))
                continue
            target = self._positions[side][lead[side]]+1
            runs.append((side, target-done[side]))
            done[side] = target
            lead[side] += 1
        for side, n in enumerate(self._lengths):
            if done[side] < n:
                runs.append((side, n-done[side]))
        return tuple(runs)

    def word(self, limit, *, stats=None):
        answer = self.runs(limit, stats=stats)
        if answer is None:
            return None
        return tuple(side for side, count in answer for _ in range(count))
