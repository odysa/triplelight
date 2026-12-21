"""Skip already witnessed positive exceptions using sparse successor maps."""
from collections import Counter
from dataclasses import dataclass

from .reserve import _UNOPENED
from .retirement import Retired, _run, _Sweep


@dataclass
class Activated(Retired):
    paid: int = 0
    cached_first: int = 0
    cached_deep: int = 0
    group_skips: int = 0
    direct_skips: int = 0
    rare_skips: int = 0
    promotions: int = 0
    local_pairs: int = 0
    local_hops: int = 0
    rewrites: int = 0
    scanned: int = 0
    successors: int = 0
    preclosed: int = 0


@dataclass
class _Span:
    start: int
    stop: int


class _Layer:
    """Global deleted intervals and per-label deletions in one fixed order."""

    def __init__(self, size, stats):
        self._stats = stats
        self._spans = [None] * (size + 1)
        self._local = {}

    def erase(self, j):
        spans = self._spans
        if spans[j] is not None:
            return
        left = spans[j - 1] if j else None
        right = spans[j + 1]
        if left is None:
            right = right or _Span(j, j + 1)
            right.start = j
            spans[j] = right
        elif right is None:
            left.stop = j + 1
            spans[j] = left
        else:
            # Every rewritten member is in an interval at least twice as long.
            big, small = left, right
            if left.stop - left.start < right.stop - right.start:
                big, small = right, left
            self._stats.rewrites += small.stop - small.start
            for i in range(small.start, small.stop):
                spans[i] = big
            big.start, big.stop = left.start, right.stop
            spans[j] = big

    def _advance(self, j):
        span = self._spans[j]
        return j if span is None else span.stop

    def mark(self, label, j):
        jumps = self._local.setdefault(label, {})
        if j in jumps:
            return False
        jumps[j] = j + 1
        return True

    def fork(self, right, order, pivot):
        layer = _Layer(len(order), self._stats)
        layer._local = {v: {j: j + 1 for j in jumps} for v, jumps in self._local.items()}
        for j, t in enumerate(order):
            if self._spans[j] is not None or pivot in right[t].reached:
                layer.erase(j)
        return layer

    def successor(self, label, start):
        j = self._advance(start)
        jumps = self._local.get(label)
        if not jumps or j not in jumps:
            return j
        path = []
        while j in jumps:
            path.append(j)
            j = self._advance(jumps[j])
        self._stats.local_hops += len(path)
        for v in path:
            jumps[v] = j
        return j


def _layout(right):
    groups = {}
    for t, cursor in right.items():
        if cursor.first is not None and cursor.first is not _UNOPENED:
            groups.setdefault(cursor.first, []).append(t)
    order = [t for group in groups.values() for t in group]
    end = {}
    size = 0
    for label, group in groups.items():
        size += len(group)
        end[label] = size
    return order, end


class _Index:
    def __init__(self, left, right, columns, opened, stats, symmetric, threshold):
        self._left = left
        self._right = right
        self._stats = stats
        self._symmetric = symmetric
        self._columns = columns
        freq = Counter(left[s].first for s in opened)
        self._tracked = {v for v, k in freq.items() if symmetric and k >= threshold}
        self._order, self._end = _layout(right)
        self._pos = {t: j for j, t in enumerate(self._order)}
        self.mass = sum(columns[t] for t in self._order)
        self._layers = [_Layer(len(self._order), stats)]
        self._pivots = {}
        for t in self._order:
            for v in right[t].reached:
                self.observe(t, v)

    def observe(self, t, v):
        if v in self._tracked and self._layers[0].mark(v, self._pos[t]):
            for layer in self._layers[1:]:
                layer.mark(v, self._pos[t])
            self._stats.local_pairs += 1
        if v in self._pivots:
            bit = self._pivots[v]
            for mask, layer in enumerate(self._layers):
                if mask & bit:
                    layer.erase(self._pos[t])

    def already_covered(self, left, right):
        return any(v in left and v in right for v in self._pivots)

    def promote(self, h):
        if h in self._pivots:
            raise ArithmeticError("a promoted meeting remained exposed")
        self._pivots[h] = len(self._layers)
        copies = [layer.fork(self._right, self._order, h) for layer in self._layers]
        self._layers.extend(copies)
        self._stats.promotions += 1

    def includes(self, t):
        return t in self._pos

    def drop(self, t):
        self.mass -= self._columns[t]
        index = self._pos.pop(t)
        for layer in self._layers:
            layer.erase(index)

    def exceptions(self, s, f, plus, meeting):
        if not meeting:
            raise ValueError("activation requires unrestricted meeting")
        row = self._left[s].reached
        start = 0
        while start < len(self._order):
            mask = sum(bit for v, bit in self._pivots.items() if v in row)
            self._stats.successors += 1
            j = self._layers[mask].successor(f, start)
            if j == len(self._order):
                break
            self._stats.scanned += 1
            t = self._order[j]
            column = self._right[t]
            if column.first == s or column.first in row:
                self._stats.group_skips += 1
                start = self._end[column.first]
                continue
            start = j + 1
            if t in row or s in column.reached or not plus and s == t:
                self._stats.direct_skips += 1
            elif self._symmetric and f in column.reached:
                if f in self._tracked:
                    raise ArithmeticError("missing reverse activation")
                self._stats.rare_skips += 1
            else:
                yield t


class _ActivatedSweep(_Sweep):
    def __init__(self, *args, symmetric, threshold, pivots, **kwargs):
        super().__init__(*args, **kwargs)
        self._symmetric = symmetric
        self._threshold = threshold
        self._limit = pivots
        self._index = None
        self._visits = {cursor: {} for cursor in self._left.values()} if pivots else {}

    def _certificate(self, rows, columns):
        if self._active is None:
            raise ValueError("activation requires the larger factor as rows")
        return super()._certificate(rows, columns)

    def _roster(self, columns, opened):
        self._reverse_ids = {cursor: t for t, cursor in self._right.items()}
        self._index = _Index(self._left, self._right, columns, opened, self._result,
                             self._symmetric, self._threshold)
        done = [t for t, v in self._right.items() if v.done and self._index.includes(t)]
        self._result.preclosed = len(done)
        return self._index, done

    def _advance(self, cursor):
        v = super()._advance(cursor)
        if v is not None:
            if cursor in self._visits:
                self._visits[cursor][v] = None
            elif self._index is not None and cursor in self._reverse_ids:
                self._index.observe(self._reverse_ids[cursor], v)
        return v

    def _decide(self, s, t):
        if self._index is None:
            raise ArithmeticError("missing grouped roster")
        stats = self._result
        before = stats.events
        answer = super()._decide(s, t)
        a, b = self._left[s], self._right[t]
        if before < stats.events:
            stats.paid += 1
        elif not answer or s in b.reached or t in a.reached or b.first in a.reached:
            raise ArithmeticError("a direct, class or exhaustion proof escaped activation")
        elif a.first in b.reached:
            stats.cached_first += 1
        else:
            stats.cached_deep += 1
        if (answer and stats.promotions < self._limit and s not in b.reached and t not in a.reached
                and b.first not in a.reached and a.first not in b.reached):
            if not self._index.already_covered(a.reached, b.reached):
                self._index.promote(next(v for v in self._visits[a] if v in b.reached))
        return answer


def evaluate(graph, sources, targets, *, plus=True, inverse=False, transpose=None,
             symmetric=True, threshold=2, pivots=0, budget=None, trace=None, decisions=None):
    """Choose the larger row factor by default. Each pivot doubles the number of layers."""
    if type(threshold) is not int or threshold < 1 or type(pivots) is not int or pivots < 0:
        raise ValueError("invalid label threshold or pivot count")
    return _run(_ActivatedSweep, Activated(), graph, sources, targets, model="meeting",
                plus=plus, inverse=inverse, transpose=transpose, budget=budget, trace=trace,
                decisions=decisions, symmetric=symmetric, threshold=threshold, pivots=pivots)
