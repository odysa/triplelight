"""Price the two outside regions of a descriptor-optimal contiguous read."""
from typing import NamedTuple

from pressure import Counts, require, select


class Work(NamedTuple):
    trials: int
    jumps: int
    probes: int


class Region(NamedTuple):
    pieces: int
    peak: int
    last: int


class Price(NamedTuple):
    calls: int
    descriptors: int
    capacity: int
    work: Work


class Replay(NamedTuple):
    calls: int
    shrink: int
    exact: int
    work: Work
    shrink_work: Work


class Directory:
    """Both directions use the same binary search over complete frame endpoints."""
    def __init__(self, axis, cap):
        self.axis = axis
        self.cap = cap
        self.trials = self.jumps = self.probes = 0

    @property
    def work(self):
        return Work(self.trials, self.jumps, self.probes)

    def width(self, start, end):
        return abs(self.axis[start] - self.axis[end])

    def jump(self, start, stop, limit):
        self.jumps += 1
        self.probes += 1
        if self.width(start, stop) <= limit:
            return stop
        step = 1 if start < stop else -1
        lo, hi = 0, abs(stop - start) - 1
        while lo < hi:
            self.probes += 1
            mid = (lo + hi + 1) // 2
            if self.width(start, start + step * mid) <= limit:
                lo = mid
            else:
                hi = mid - 1
        return start + step * lo

    def count(self, start, stop):
        pieces = peak = last = 0
        while start != stop:
            after = self.jump(start, stop, self.cap)
            require(after != start, "frame exceeds physical cap")
            last = self.width(start, after)
            peak = max(peak, last)
            pieces += 1
            start = after
        return Region(pieces, peak, last)


class Flanks:
    """Outside pieces are counted once. A capacity trial leaves the two smallest tails."""
    def __init__(self, directory, left, right):
        self.d = directory
        self.left = left
        self.right = right
        self.l = directory.count(*left)
        self.r = directory.count(*right)

    def tail(self, span, pieces, q):
        at, stop = span
        for _ in range(pieces - 1):
            after = self.d.jump(at, stop, min(q, self.d.cap))
            # One more frame would change this endpoint at the next threshold.
            require(after != stop, "outer region consumed in too few pieces")
            self.d.probes += 1
            threshold = self.d.width(at, after + (1 if at < stop else -1))
            if threshold <= self.d.cap:
                self.change = min(self.change, threshold)
            if after == at:
                return None
            self.used = max(self.used, self.d.width(at, after))
            at = after
        return self.d.width(at, stop)

    def minimum(self, obligation):
        def mean(span, region):
            if not region.pieces:
                return 0
            return (self.d.width(*span) + region.pieces - 1) // region.pieces

        lo = max(mean(self.left, self.l), mean(self.right, self.r))
        # At physical capacity all globally eligible contacts are attainable.
        hi = max(self.l.peak, self.r.peak, obligation(self.l.last, self.r.last, True))
        if max(self.l.pieces, self.r.pieces) <= 1:
            return hi
        while lo < hi:
            q = (lo + hi) // 2
            self.d.trials += 1
            self.used, self.change = 0, hi
            l = self.tail(self.left, self.l.pieces, q)
            r = self.tail(self.right, self.r.pieces, q) if l is not None else None
            due = None if r is None else obligation(l, r, False)
            if due is not None and due <= q:
                # This exact grouping also fits its attained maximum.
                hi = max(self.used, due)
                require(hi >= lo, "upper estimate dropped below certificate")
            else:
                # Until the first failing cut can move, the residuals stay fixed.
                lo = self.change if due is None else min(self.change, due)
                require(q < lo <= hi, "capacity search made no progress")
        return hi


class Contact:
    """Single- or double-sided contact with the held interval."""
    def __init__(self, directory, window, calls, arena):
        i, self.a, self.b, j = window
        require(0 <= i <= self.a < self.b <= j < len(directory.axis), "invalid opening")
        self.d = directory
        # Count the right region inward so its last piece is the adjacent one.
        self.outside = f = Flanks(directory, (i, self.a), (j, self.b))
        held = directory.count(self.a, self.b)
        start = held.pieces if i == self.a else directory.count(i, self.b).pieces
        end = held.pieces if j == self.b else directory.count(self.a, j).pieces
        total = end if i == self.a else start if j == self.b else directory.count(i, j).pieces
        self.base = q = Counts(f.l.pieces, held.pieces, f.r.pieces, start, end, total)
        self.choice = select(q, q.total if calls is None else calls)
        d = self.choice.descriptors
        self.table = {0: 0, 2: 32, 3: 48, 4: 32}[d]
        self.fee = self.table if arena else 0
        if d == 2:
            self.join_l = q.align_right == self.choice.calls
            self.join_r = q.align_left == self.choice.calls
            self.last = held.last
            if self.join_l and f.l.pieces > 1:
                self.first = (held.last if held.pieces == 1 else
                              directory.count(self.b, self.a).last)

    def single(self, left, right, initial):
        candidates = []
        if self.join_l and (initial or self.outside.l.pieces == 1
                            or left + self.first <= self.d.cap):
            candidates.append(max(left + self.fee, right))
        if self.join_r and (initial or self.outside.r.pieces == 1
                            or right + self.last <= self.d.cap):
            candidates.append(max(left, right + self.fee))
        return min(candidates, default=None)

    def bridge(self, left, right):
        # Both boundaries cross, with at least two held pieces. Greedily
        # fill the first h-1, leaving capacity for the right contact.
        h = self.choice.calls + 2 - self.base.left - self.base.right
        require(h >= 2, "missing second contact")
        at = self.a
        for n in range(h - 1):
            end = self.d.jump(at, self.b, self.d.cap - (0 if n else left))
            if end == at:
                return False
            require(end < self.b, "right boundary alignment was possible")
            at = end
        return self.d.width(at, self.b) + right <= self.d.cap

    def due(self, left, right, initial):
        if self.choice.descriptors == 0:
            return max(left, right)
        if self.choice.descriptors == 2:
            return self.single(left, right, initial)
        if self.choice.descriptors == 3:
            combined = left + right
            if initial or combined + self.d.width(self.a, self.b) <= self.d.cap:
                return combined + self.fee
            return None
        if initial or self.bridge(left, right):
            return max(left, right) + self.fee
        return None

    def optimum(self):
        q = self.outside.minimum(self.due)
        return Price(self.choice.calls, self.choice.descriptors, q + self.table - self.fee,
                     self.d.work)


def opening(axis, window, cap, budget=None, *, arena=False):
    return Contact(Directory(axis, cap), window, budget, arena).optimum()


def replay(axis, demand, held, cap):
    i, j = demand
    a, b = held
    require(0 <= i < j < len(axis) and 0 <= a < b < len(axis), "invalid replay")
    # Both original controls issued forwards, including the right range.
    d = Directory(axis, cap)
    pieces = Flanks(d, (i, min(j, max(i, a))), (max(i, min(j, b)), j))
    first = d.work
    exact = pieces.minimum(lambda l, r, _: max(l, r))
    return Replay(pieces.l.pieces + pieces.r.pieces, max(pieces.l.peak, pieces.r.peak),
                  exact, d.work, first)
