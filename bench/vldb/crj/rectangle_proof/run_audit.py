"""Reconstruct interval supports, raw contacts and complete offline cut prices."""
from collections import Counter
from functools import partial

from .lane_oracle import dynamic, minimum
from .run_join import _Intervals, _Jump
from .two_ends import _play


def support(values):
    remaining = set(values)
    groups = set()
    for lo in sorted(values):
        if lo in remaining:
            hi = lo
            while hi in remaining:
                remaining.remove(hi)
                hi += 1
            groups.add((lo, hi-1))
    return groups


def verify(runs, values):
    entries, previous, span = set(), None, runs.first
    while span:
        if (span.prev is not previous or (span.lo, span.hi) in entries
                or runs.left is not None and runs.left[span.lo] is not span
                or runs.right is not None and runs.right[span.hi] is not span):
            raise ArithmeticError("broken interval list")
        entries.add((span.lo, span.hi))
        previous, span = span, span.next
    if (previous is not runs.last or runs.size != len(values)
            or len(entries) != len(runs) or runs.right is not None and len(entries) != len(runs.right)
            or entries != support(values)):
        raise ArithmeticError("nonmaximal interval support")


class _Exact(_Intervals):
    def __init__(self, *args, **kwargs):
        self.seen = None
        self.queries = []
        self.score = Counter()
        self.points = 0
        super().__init__(*args, **kwargs)

    def start(self, side, seen):
        self.seen = seen
        self.frozen = {v: {j for j in group if j < self.front}
                       for v, group in self.groups[1-side].items()}
        super().start(side, seen)

    def _offer(self, opposite, vertex):
        runs = self.index[opposite].get(vertex)
        partners = self.frozen.get(vertex, set())
        if runs:
            verify(runs, partners)
            span = runs.first
            while span:
                self.released += 1
                for rank in range(span.lo, span.hi+1):
                    self.first.setdefault(rank, self.released)
                span = span.next
        elif partners:
            raise ArithmeticError("missing interval support")
        super()._offer(opposite, vertex)

    def ready(self, opposite, candidate, seen, other):
        result = super().ready(opposite, candidate, seen, other)
        smaller, larger = (seen, other) if len(seen) <= len(other) else (other, seen)
        actual, cost = False, 0
        for vertex in smaller:
            cost += 1
            if vertex in larger:
                actual = True
                break
        if result != actual or (candidate in self.first) != actual:
            raise ArithmeticError("stale strip comparison")
        self.queries.append((self.released, self.first.get(candidate, self.released), cost))
        return result

    def _usage(self):
        s = self.stats
        return s["stamp_scans"]*self.write, s["raw_scans"]*self.probe, s["clock"]

    def end_strip(self):
        if self.seen is not None:
            for vertex in self.seen:
                ranks = self.frozen.get(vertex, set())
                self.score[vertex] += len(support(ranks))
                self.points += len(ranks)
            self.seen = None
        if self.queries:
            opt, prefix = minimum(self.queries, self.write, self.probe)
            stamps, raw, clock = (v-u for v, u in zip(self._usage(), self.base))
            if (opt != dynamic(self.queries, self.write, self.probe)
                    or max(stamps, raw) > clock or clock > opt):
                raise ArithmeticError("wrong conditional price")
            self.stats.update(oracle=opt, strips=1, tight=stamps+raw == 2*opt > 0,
                              partial=0 < prefix < self.released)
        self.queries, self.released, self.first = [], 0, {}
        self.base = self._usage()
        super().end_strip()

    def report(self):
        super().report()
        for side in (0, 1):
            for value, ranks in self.groups[side].items():
                verify(self.index[side][value], ranks)
        if (self.stats["run_area"] != sum(self.score.values())
                or self.stats["point_area"] != self.points
                or self.compressed and self.prices != self.score):
            raise ArithmeticError("wrong run score")


def audit(graph, left, right, *, guard=(1, 4), width=2, suffix=False, inverse=False,
          compressed=True, jump=True, tariff=(1, 1)):
    join = partial(_Exact, compressed=compressed, jump=jump, mode="race", tariff=tariff)
    return _play(graph, left, right, guard, width, "packed", suffix, inverse, None, _Jump, join)
