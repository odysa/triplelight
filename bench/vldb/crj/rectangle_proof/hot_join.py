"""Reassign bounded meeting slots using only current incidence counts."""
from functools import partial
from heapq import heappush, heapreplace

from .two_ends import _Run, _play


def area(f, r):
    """Interior pairs after removing each side's first incidence."""
    return max(0, f-1)*max(0, r-1)


class Registry:
    """Emit each interior cell at most once, including across repeated ownership."""
    def __init__(self, width, stats, *, budget=None, margin=True):
        self.width, self.stats = width, stats
        self.budget, self.margin = budget, margin
        self.groups = {}, {}
        self.labels, self.known = [], set()
        self.stored = {}
        self.overflow = False
        self.changes = []

    def _charge(self, size, interior):
        if self.budget is not None and self.stats["emitted"] + size > self.budget:
            self.overflow = True
            self.stats["overflow"] = 1
            self.stats["denied_at"] = self.stats["incidences"]
            self.stats["denied_batch"] = size
            return False
        self.stats["emitted"] += size
        self.stats["emissions"] += size - interior
        self.stats["interior"] += interior
        return True

    def _store(self, value):
        left, right = (g[value] for g in self.groups)
        f, r = len(left), len(right)
        a, b = self.stored.get(value, (0, 0))
        if not self._charge(f*r - a*b, area(f, r) - area(a, b)):
            return False
        for j in range(b, r):
            for i in range(a):
                self.known.add((left[i], right[j]))
        for i in range(a, f):
            for j in range(r):
                self.known.add((left[i], right[j]))
        self.stored[value] = f, r
        return True

    def _value(self, vertex):
        return area(*(len(g.get(vertex, ())) for g in self.groups))

    def _score(self, slot):
        self.stats["price_reads"] += 1
        return self._value(self.labels[slot])

    def add(self, side, index, value):
        if self.overflow:
            return
        own = self.groups[side].setdefault(value, [])
        own.append(index)
        self.stats["incidences"] += 1
        if self.groups[1-side].get(value):
            self._consider(value)

    def _consider(self, value):
        if value in self.labels:
            return
        score = self._value(value)
        if not score:
            self._store(value)
            return
        slot, previous = len(self.labels), None
        if slot < self.width:
            self.labels.append(value)
        elif self.width:
            slot = min(range(self.width), key=self._score)
            margin = sum(len(g[value]) for g in self.groups) if self.margin else 0
            if score <= self._score(slot) + margin:
                self._store(value)
                return
            previous = self.labels[slot]
            if not self._store(previous):
                return
            self.labels[slot] = value
            self.stats["replacements"] += 1
        else:
            self._store(value)
            return
        self.changes.append((slot, previous, value))
        self.stats["placements"] += 1

    def ready(self, i, j):
        self.stats["sparse_tests"] += 1
        return (i, j) in self.known

    def report(self):
        if self.overflow:
            return
        largest, total = [], 0
        for value in self.groups[0]:
            score = self._value(value)
            total += score
            if len(largest) < self.width:
                heappush(largest, score)
            elif largest and score > largest[0]:
                heapreplace(largest, score)
        self.stats["area"] = total
        self.stats["residual"] = total - sum(largest)

    def install(self, axes):
        for slot, old, new in self.changes:
            bit = 1 << slot
            for value in (old, new):
                if value is None:
                    continue
                for axis, groups in zip(axes, self.groups):
                    self.stats["slot_scans"] += len(groups[value])
                    for i in groups[value]:
                        if i < axis.used and axis.closed[i] is None:
                            before = axis.masks[i]
                            mask = before | bit if value == new else before & ~bit
                            axis.refresh(i, mask)
        self.changes.clear()


class _Changing(_Run):
    def install(self):
        if self.meet.changes:
            self.meet.install(self.axes)
            self.selected[:] = self.meet.labels

    def round(self, i, j):
        arrivals = self.view.round(i, j)
        self.install()
        return arrivals

    def finish(self, complete):
        self.meet.report()
        return super().finish(complete)


def solve(graph, left, right, *, guard=(1, 4), width=2, suffix=False, inverse=False, cap=None,
          budget=None, margin=True):
    """Bound hash insertions and fall back to exact intersection on first denial."""
    if budget is not None and (type(budget) is not int or budget < 0):
        raise ValueError("expected a nonnegative pair budget")
    join = partial(Registry, budget=budget, margin=margin)
    return _play(graph, left, right, guard, width, "packed", suffix, inverse, cap, _Changing, join)
