"""Exact meeting witnesses with one strip of scratch marks and no pair table."""
from collections import Counter, deque
from functools import partial

from .hot_join import Registry, _Changing
from .two_ends import _play


class Stamps(Registry):
    """Opposite incidences ordered by activation instead of first discovery."""
    def __init__(self, width, stats, *, lengths, price=True, mode="race", tariff=(1, 1)):
        super().__init__(width, stats)
        if mode not in ("race", "eager", "raw", "reset"):
            raise ValueError("unknown strip join")
        self.write, self.probe = tariff
        if any(type(c) is not int or c <= 0 for c in (self.write, self.probe)):
            raise ValueError("expected positive integer prices in a common unit")
        self.mode = mode
        self.front, self.price = 0, price
        self.old = {}, {}
        self.marks = tuple([-1]*n for n in lengths) if self.mode != "raw" else ((), ())
        self.stats["stamp_words"] = sum(map(len, self.marks))
        self.prices, self.spent = Counter(), Counter()
        self.end_strip()

    def _value(self, vertex):
        return self.prices[vertex] if self.price else super()._value(vertex)

    def add(self, side, rank, value):
        other = self.groups[1-side].get(value)
        if other and value in self.groups[side]:
            increment = len(other)-1
            if rank < self.front:
                expired = len(self.old[1-side].get(value, ()))
                increment -= expired - int(other[0] < self.front)
            self.prices[value] += increment
        if rank < self.front:
            self.old[side].setdefault(value, []).append(rank)
            self.stats["activated"] += 1
        super().add(side, rank, value)

    def _store(self, value):
        # This callback handles both new unselected incidences and slot losses.
        # A first query will instead look at the fresh role's whole visible set.
        self.spent[value] = self._value(value)
        if self.fresh is not None and value in self.fresh and value not in self.swept:
            self.pending[value] = None
            self.stats["queued"] += 1
        return True

    def end_strip(self):
        self.fresh = None
        self.pending = {}
        self.swept = set()
        self.marked = 0
        self.queue, self.offset = deque(), 0
        self.credit = 0

    def next_front(self, axes):
        for side, axis in enumerate(axes):
            if self.front < axis.n:
                seen = axis.tapes[self.front].seen
                self.stats["activated"] += len(seen)
                for v in seen:
                    self.old[side].setdefault(v, []).append(self.front)
        self.front += 1

    def _stamp(self, marks, partner):
        self.stats["stamp_scans"] += 1
        if marks[partner] != self.front:
            marks[partner] = self.front
            self.marked += 1
            self.stats["unique_marks"] += 1
            self.stats["peak_marks"] = max(self.stats["peak_marks"], self.marked)

    def _offer(self, opposite, vertex):
        partners = self.old[opposite].get(vertex, ())
        self.stats["offered"] += len(partners)
        if self.mode == "eager":
            for rank in partners:
                self._stamp(self.marks[opposite], rank)
        elif partners:
            # Later growth affects only a partner already being settled.
            self.queue.append((partners, len(partners)))
            self.stats["blocks"] += 1

    def _prepare(self, opposite, seen):
        if self.fresh is None:
            self.fresh = seen
            self.pending.update(seen)
            self.stats["initial"] += len(seen)
        elif self.fresh is not seen:
            raise ArithmeticError("changed fresh role before ending strip")
        for v in self.pending:
            if v in self.labels:
                continue
            self.swept.add(v)
            self._offer(opposite, v)
        self.pending.clear()

    def _hit(self, opposite, candidate):
        return self.marks[opposite][candidate] == self.front

    def _consume(self, opposite, candidate):
        partners, stop = self.queue[0]
        rank = partners[self.offset]
        self._stamp(self.marks[opposite], rank)
        self.offset += 1
        if self.offset == stop:
            self.queue.popleft()
            self.offset = 0
        return rank == candidate

    def _race(self, opposite, candidate, small, large):
        if self.mode == "reset":
            self.stats["lost_credit"] += self.credit
            self.credit = 0
        entries = iter(small)
        remaining, due = len(small), self.probe
        while remaining and self.queue:
            delay = self.write - self.credit
            if delay <= due:
                self.stats["clock"] += delay
                self.credit = 0
                due -= delay
                hit = self._consume(opposite, candidate)
                if hit or not self.queue:
                    self.stats["first_stops"] += 1
                    return hit
            else:
                self.stats["clock"] += due
                self.credit += due
                self.stats["raw_scans"] += 1
                if next(entries) in large:
                    return True
                remaining -= 1
                due = self.probe
        return False

    def ready(self, opposite, candidate, seen, other):
        self.stats["tests"] += 1
        small, large = (seen, other) if len(seen) <= len(other) else (other, seen)
        if self.mode == "raw":
            for v in small:
                self.stats["raw_scans"] += 1
                if v in large:
                    return True
            return False
        self._prepare(opposite, seen)
        if self._hit(opposite, candidate):
            self.stats["hits"] += 1
            return True
        return self.mode != "eager" and self._race(opposite, candidate, small, large)

    def report(self):
        super().report()
        self.stats["potential"] = sum(self.spent.values())
        self.stats["useful"] = sum(self.prices.values())


class _Lane(_Changing):
    def corner(self, k):
        if not super().corner(k):
            return False
        self.meet.next_front(self.axes)
        return True

    def strip(self, side, k):
        done = super().strip(side, k)
        self.meet.end_strip()
        return done

    def known(self, i, j, a, b):
        if i == j:
            start = self.view.work["memberships"]
            result = self.view._first(a, b)
            self.stats["corner_tests"] += self.view.work["memberships"] - start
            return result
        if self.view._present(a.key, b) or self.view._present(b.key, a):
            return True
        # The ordered directory already ruled out a common held label.
        if i > j:
            return self.meet.ready(1, j, a.seen, b.seen)
        return self.meet.ready(0, i, b.seen, a.seen)


def solve(graph, left, right, *, guard=(1, 4), width=2, suffix=False, inverse=False, cap=None,
          price=True, mode="race", tariff=(1, 1)):
    """Test positive-length single-predicate rectangles in ascending rank order."""
    join = partial(Stamps, lengths=(len(left), len(right)), price=price, mode=mode, tariff=tariff)
    return _play(graph, left, right, guard, width, "packed", suffix, inverse, cap, _Lane, join)
