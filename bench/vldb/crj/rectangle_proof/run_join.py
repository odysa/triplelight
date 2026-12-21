"""Consume active rank intervals in place of individual stamped cells."""
from functools import partial
from heapq import heappop, heappush

from .lane_join import Stamps, _Lane
from .two_ends import _play


class _Span:
    __slots__ = ("lo", "hi", "prev", "next")

    def __init__(self, rank, tail):
        self.lo = self.hi = rank
        self.prev, self.next = tail, None


class Runs:
    """Insert unique ranks, splicing in O(1) expected time at interval ends."""
    __slots__ = ("first", "last", "left", "right", "size")

    def __init__(self):
        self.first = self.last = None
        self.left = self.right = None
        self.size = 0

    def __len__(self):
        return len(self.left) if self.left is not None else int(self.first is not None)

    def add(self, rank):
        self.size += 1
        if self.first is None:
            self.first = self.last = _Span(rank, None)
            return
        if self.left is None:
            if self.first.hi+1 == rank:
                self.first.hi = rank
                return
            if self.first.lo-1 == rank:
                self.first.lo = rank
                return
            self.left = {self.first.lo: self.first}
            self.right = {self.first.hi: self.first}
        a, b = self.right.pop(rank-1, None), self.left.pop(rank+1, None)
        if a is None:
            if b is None:
                b = _Span(rank, self.last)
                if self.last is None:
                    self.first = b
                else:
                    self.last.next = b
                self.last = self.right[rank] = b
            else:
                b.lo = rank
            self.left[rank] = b
            return
        if b is None:
            a.hi = rank
        else:
            if b.prev is None:
                self.first = b.next
            else:
                b.prev.next = b.next
            if b.next is None:
                self.last = b.prev
            else:
                b.next.prev = b.prev
            a.hi = b.hi
        self.right[a.hi] = a


class _Intervals(Stamps):
    """Freeze the opposite supports through each increasing strip."""
    def __init__(self, *args, compressed, jump, **kwargs):
        self.compressed = compressed
        self.jump = jump
        self.index = {}, {}
        self.deferred = []
        super().__init__(*args, lengths=(), **kwargs)

    def _insert(self, side, rank, value):
        group = self.index[side].get(value)
        if group is None:
            group = self.index[side][value] = Runs()
        group.add(rank)
        if self.compressed:
            self.stats["activated"] += 1

    def _expose(self, side, value):
        runs = self.index[1-side].get(value)
        if runs:
            self.stats["run_area"] += len(runs)
            self.stats["point_area"] += runs.size
            if self.compressed:
                self.prices[value] += len(runs)
                self._consider(value)

    def start(self, side, seen):
        self.side = side
        self.stats["price_initial"] += len(seen)
        for value in seen:
            self._expose(side, value)

    def add(self, side, rank, value):
        if rank < self.front:
            self.deferred.append((side, rank, value))
            self.stats["deferred"] += 1
        if self.compressed:
            self.groups[side].setdefault(value, []).append(rank)
            self.stats["incidences"] += 1
        else:
            super().add(side, rank, value)
        if side == self.side:
            self._expose(side, value)

    def next_front(self, axes):
        for side, axis in enumerate(axes):
            if self.front < axis.n:
                for value in axis.tapes[self.front].seen:
                    self._insert(side, self.front, value)
        if self.compressed:
            self.front += 1
        else:
            super().next_front(axes)

    def end_strip(self):
        for entry in self.deferred:
            self._insert(*entry)
        self.deferred.clear()
        self.side = None
        self.until = -1
        self.waiting = []
        self.upper = {}
        super().end_strip()

    def _visit(self, span):
        self.stats["stamp_scans"] += 1
        if span.lo <= self.current:
            self.until = max(self.until, span.hi)
        elif span.lo in self.upper:
            self.upper[span.lo] = max(span.hi, self.upper[span.lo])
            self.stats["coalesced"] += 1
        else:
            heappush(self.waiting, span.lo)
            self.upper[span.lo] = span.hi
            self.stats["pushed"] += 1
            self.stats["peak_pending"] = max(self.stats["peak_pending"], len(self.waiting))

    def _offer(self, opposite, vertex):
        runs = self.index[opposite].get(vertex)
        if not runs:
            return
        self.stats["offered"] += runs.size
        self.stats["intervals"] += len(runs)
        span = runs.first
        if self.mode == "eager":
            while span:
                self._visit(span)
                span = span.next
        else:
            self.queue.append(span)
            self.stats["blocks"] += 1

    def _consume(self, opposite, candidate):
        span = self.queue[0]
        self._visit(span)
        if span.next:
            self.queue[0] = span.next
        else:
            self.queue.popleft()
        return self.until >= candidate

    def _hit(self, opposite, candidate):
        return self.limit(candidate) >= candidate

    def limit(self, rank):
        while self.waiting and self.waiting[0] <= rank:
            hi = self.upper.pop(heappop(self.waiting))
            self.until = max(self.until, hi)
            self.stats["popped"] += 1
        return self.until

    def ready(self, opposite, candidate, seen, other):
        self.current = candidate
        return super().ready(opposite, candidate, seen, other)


class _Jump(_Lane):
    def strip(self, side, k):
        self.meet.start(side, self.axes[side].tapes[k].seen)
        self.install()
        return super().strip(side, k)

    def candidate(self, other, tape):
        if not self.meet.jump:
            return super().candidate(other, tape)
        incoming = self.mask(tape)
        while True:
            rank = other.slots.take(incoming)
            if rank == other.n:
                return rank
            limit = self.meet.limit(rank)
            if limit < rank:
                return rank
            other.slots.start(limit+1)
            self.stats["jumps"] += 1


def solve(graph, left, right, *, guard=(1, 4), width=2, suffix=False, inverse=False, cap=None,
          compressed=True, jump=True, mode="race", tariff=(1, 1)):
    """Intervals with either run-based or individual-pair slot pricing."""
    if mode not in ("race", "eager"):
        raise ValueError("expected race or eager")
    join = partial(_Intervals, compressed=compressed, jump=jump, mode=mode, tariff=tariff)
    return _play(graph, left, right, guard, width, "packed", suffix, inverse, cap, _Jump, join)
