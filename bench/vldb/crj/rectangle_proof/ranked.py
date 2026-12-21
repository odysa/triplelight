"""Promote vertex witnesses with permanent assignments or a supplied replacement rule."""
from collections import defaultdict
from dataclasses import dataclass

from .activation import _layout
from .quorum import Quorum
from .rank_order import Ordinals, Runs
from .retirement import Retired, _run, _Sweep


@dataclass
class Ranked(Retired):
    updates: int = 0
    histograms: int = 0
    lookups: int = 0
    segments: int = 0
    interval_checks: int = 0
    width: int = 0
    assignments: int = 0
    promotions: int = 0
    local_pairs: int = 0
    paid: int = 0
    cached_new: int = 0
    cached_conflict: int = 0
    cached_order: int = 0
    group_skips: int = 0
    direct_skips: int = 0
    universal_skips: int = 0
    dense_slots: int = 0
    dense_jumps: int = 0
    dense_misses: int = 0
    locks: int = 0
    rewrites: int = 0


class _Portfolio:
    def __init__(self, left, right, columns, opened, stats, prefix, guard, choose):
        self._left = left
        self._right = right
        self._stats = stats
        self._prefix = prefix
        self._weight = columns
        self._choose = choose
        self._tracked = {left[s].first for s in opened}
        self._order, self._end = _layout(right)
        self._pos = {t: j for j, t in enumerate(self._order)}
        self.mass = sum(columns[t] for t in self._order)
        self._index = Ordinals(len(self._order), stats)
        self._runs = Runs()
        self._rank = {}
        self._owner = {}
        self._labels = defaultdict(set)
        self._waiting = defaultdict(set)
        self._guard = Quorum(len(self._order), stats, guard == "dense") if guard else None
        self._new = [], []
        for t in self._order:
            for value in right[t].reached:
                self.arrive(t, value)
                if self._guard:
                    self._guard.observe(self._pos[t], value)

    def includes(self, t):
        return t in self._pos

    def drop(self, t):
        owner = self._owner.get(t)
        self.mass -= self._weight[t]
        self._index.transfer(self._pos.pop(t), self._rank.get(owner, 0), None, self._labels[t])

    def _assign(self, t, vertex):
        if t not in self._pos or t in self._owner:
            return
        self._owner[t] = vertex
        self._stats.assignments += 1
        self._index.transfer(self._pos[t], 0, self._rank[vertex], self._labels[t])

    def arrive(self, t, vertex):
        """Record a new reverse fact or a repeated occurrence of a known one."""
        if self._choose is None and t not in self._owner:
            if vertex in self._rank:
                self._assign(t, vertex)
            else:
                self._waiting[vertex].add(t)
        if vertex in self._tracked and vertex not in self._labels[t]:
            self._labels[t].add(vertex)
            self._stats.local_pairs += 1
            self._index.block(self._pos[t], vertex, self._rank.get(self._owner.get(t), 0))

    def reach(self, vertex):
        if vertex in self._rank:
            self._runs.add(self._rank[vertex])

    def delivered(self, t, vertex):
        if self._guard:
            self._new[t is None].append(vertex)
        if t is None:
            self.reach(vertex)
        else:
            self.arrive(t, vertex)

    def _replace(self, s, t):
        left = self._left[s].reached
        right = self._right[t].reached
        old = self._owner.get(t)
        if old in left:
            raise ArithmeticError("a sampled owner was not hidden")
        vertex = self._choose(s, t, left, right)
        if vertex not in left or vertex not in right:
            raise ArithmeticError("replacement is not a current witness")
        if vertex not in self._rank:
            self._stats.promotions += 1
            self._rank[vertex] = self._stats.promotions
            self.reach(vertex)
        self._stats.cached_conflict += old is not None
        self._stats.cached_new += old is None
        self._stats.assignments += 1
        self._owner[t] = vertex
        self._index.transfer(self._pos[t], self._rank.get(old, 0), self._rank[vertex], self._labels[t])

    def explain(self, s, t, answer, paid):
        """A permanent assignment can also be learned after a paid visit."""
        if self._guard:
            self._guard.refresh(self._pos[t], *self._new)
            self._new = [], []
        left = self._left[s]
        right = self._right[t]
        stats = self._stats
        if paid:
            stats.paid += 1
        if (not answer or s in right.reached or t in left.reached
                or left.first in right.reached or right.first in left.reached):
            if not paid:
                raise ArithmeticError("first or direct hit escaped the rank index")
            return
        if self._choose is not None:
            if not paid:
                self._replace(s, t)
            return
        if t in self._owner:
            if not paid:
                if self._owner[t] not in left.reached:
                    stats.cached_conflict += 1
                elif self._prefix:
                    stats.cached_order += 1
                else:
                    raise ArithmeticError("a known rank was not hidden")
            return
        # Each reverse tape is scanned for a nomination at most once.
        vertex = min(v for v in right.reached if v in left.reached)
        if vertex in self._rank:
            raise ArithmeticError("missed a previous promotion")
        stats.cached_new += not paid
        stats.promotions += 1
        self._rank[vertex] = stats.promotions
        self.reach(vertex)
        for column in self._waiting.pop(vertex):
            self._assign(column, vertex)
        if t not in self._owner:
            raise ArithmeticError("promotion did not cover its column")

    def exceptions(self, s, f, plus, meeting):
        if not meeting:
            raise ValueError("rank activation requires unrestricted meeting")
        row = self._left[s].reached
        if self._guard:
            self._guard.start(row)
        self._runs = Runs()
        for vertex in row:
            self.reach(vertex)
        start = 0
        while start < len(self._order):
            if self._guard and self._guard.complete():
                break
            hidden = self._runs.prefix() if self._prefix else self._runs.intervals()
            j = self._index.successor(start, f, hidden)
            if j == len(self._order):
                break
            if self._guard:
                start = self._guard.missing(j)
                if start > j:
                    continue
            t = self._order[j]
            column = self._right[t]
            if column.first == s or column.first in row:
                self._stats.group_skips += 1
                start = self._end[column.first]
                continue
            start = j + 1
            if t in row or s in column.reached or not plus and s == t:
                self._stats.direct_skips += 1
            else:
                yield t


class _RankSweep(_Sweep):
    def __init__(self, *args, prefix, guard, choose=None, **kwargs):
        super().__init__(*args, **kwargs)
        self._prefix = prefix
        self._guard = guard
        self._choose = choose
        self._index = None

    def _roster(self, columns, opened):
        self._reverse_ids = {cursor: t for t, cursor in self._right.items()}
        self._index = _Portfolio(self._left, self._right, columns, opened, self._result,
                                 self._prefix, self._guard, self._choose)
        return self._index, [t for t, v in self._right.items() if v.done and self._index.includes(t)]

    def _advance(self, cursor):
        vertex = super()._advance(cursor)
        if vertex is not None and self._index is not None:
            self._index.delivered(self._reverse_ids.get(cursor), vertex)
        return vertex

    def _decide(self, s, t):
        before = self._result.events
        answer = super()._decide(s, t)
        self._index.explain(s, t, answer, before != self._result.events)
        return answer


def evaluate(graph, sources, targets, *, plus=True, inverse=False, prefix=False, guard=None,
             budget=None, trace=None, decisions=None):
    """Use all promoted ranks reached by a row, or only its longest initial prefix."""
    if guard not in (None, "universal", "dense"):
        raise ValueError("unknown reverse quorum")
    return _run(_RankSweep, Ranked(), graph, sources, targets, model="meeting",
                plus=plus, inverse=inverse, budget=budget, trace=trace,
                decisions=decisions, prefix=prefix, guard=guard)
