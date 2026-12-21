"""Exact FIFO prefix prices. Offline controls deliberately inspect all partners."""
from collections import Counter
from functools import partial

from .lane_join import Stamps, _Lane
from .two_ends import _play


def minimum(queries, write, probe):
    """Price each possible last useful FIFO position."""
    savings = Counter()
    for _, threshold, raw in queries:
        savings[threshold] += raw*probe
    remaining = sum(savings.values()) - savings.pop(0, 0)
    best = remaining, 0
    for position in sorted(savings):
        remaining -= savings[position]
        best = min(best, (position*write + remaining, position))
    return best


def dynamic(queries, write, probe):
    """Separate dynamic program over all release-feasible FIFO depths."""
    prev = [0]
    for released, threshold, raw in queries:
        next_costs = []
        base = prev[0]
        for x in range(released+1):
            if x < len(prev):
                base = min(base, prev[x] - x*write)
            next_costs.append(base + x*write + (raw*probe if x < threshold else 0))
        prev = next_costs
    return min(prev)


class _Audit(Stamps):
    def __init__(self, *args, verify, **kwargs):
        self.verify = verify
        self.queries = []
        super().__init__(*args, **kwargs)

    def _offer(self, opposite, vertex):
        partners = self.old[opposite].get(vertex, ())
        if self.verify:
            earlier = [i for i in self.groups[opposite].get(vertex, ()) if i < self.front]
            if sorted(earlier) != sorted(partners):
                raise ArithmeticError("late or omitted activation")
        for i in partners:
            self.released += 1
            self.first.setdefault(i, self.released)
        super()._offer(opposite, vertex)

    def ready(self, opposite, candidate, seen, other):
        verdict = super().ready(opposite, candidate, seen, other)
        if self.verify and any(v not in self.swept and v not in self.labels
                               and self.old[opposite].get(v) for v in seen):
            raise ArithmeticError("unreleased meeting")
        a, b = (seen, other) if len(seen) <= len(other) else (other, seen)
        cost, actual = 0, False
        for v in a:
            cost += 1
            if v in b:
                actual = True
                break
        if (verdict != actual or (candidate in self.first) != actual
                or any(v in seen and v in other for v in self.labels)):
            raise ArithmeticError("invalid disjoint-mask intersection")
        threshold = self.first.get(candidate, self.released)
        self.queries.append((self.released, threshold, cost))
        return verdict

    def _usage(self):
        s = self.stats
        return (s["stamp_scans"]*self.write, s["raw_scans"]*self.probe,
                s["clock"], s["first_stops"])

    def end_strip(self):
        if self.queries:
            opt, cutoff = minimum(self.queries, self.write, self.probe)
            if self.verify:
                if dynamic(self.queries, self.write, self.probe) != opt:
                    raise ArithmeticError("prefix price disagrees with independent DP")
                self.stats["dp_strips"] += 1
            stamp, raw, clock, wins = (x-y for x, y in zip(self._usage(), self.base))
            if (max(stamp, raw) > clock or clock > opt or stamp+raw > 2*opt
                    or self.write == self.probe == 1 and stamp + raw != 2*clock - wins):
                raise ArithmeticError((self.queries, opt, cutoff, stamp, raw, clock))
            full = sum(x[2] for x in self.queries)*self.probe
            eager = self.released*self.write
            self.stats.update(strips=1, oracle=opt, ideal_raw=full, ideal_fifo=eager,
                              better=min(full, eager) > opt, ratio_tight=opt > 0 and stamp+raw == 2*opt,
                              partial=0 < cutoff < self.released, saved=min(full, eager)-opt)
        super().end_strip()
        self.queries, self.first, self.released = [], {}, 0
        self.base = self._usage()


def audit(graph, left, right, *, guard=(1, 4), width=2, suffix=False, inverse=False, cap=None,
          price=True, tariff=(1, 1), verify=True):
    join = partial(_Audit, lengths=(len(left), len(right)), price=price, tariff=tariff, verify=verify)
    return _play(graph, left, right, guard, width, "packed", suffix, inverse, cap, _Lane, join)
