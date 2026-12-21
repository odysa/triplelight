"""Binary orientation oracle by exhaustive transitions at every recorded strip."""
from collections import Counter
from functools import partial
from math import inf

from .disagreement_join import _Union, factory
from .partition_join import _Partition, guard
from .two_ends import _play


class Pair:
    """Two states indexed by the head. The initial head is the support owner."""
    def __init__(self, first, popular):
        self.ends = first, popular
        self.dp = [inf, 0]
        self.fi = [0, 0]
        self.head = 1
        self.scans = 0
        self.contacts = 0

    def expose(self, order):
        hit = [v in order for v in self.ends]
        self.dp = [min(self.dp[p]+int(hit[1-p] or p != j) for p in range(2))
                   for j in range(2)]
        self.scans += hit[1-self.head]
        if any(hit):
            self.contacts += 1
            self.head = min(range(2), key=lambda j: order.get(self.ends[j], inf))
            for j in range(2):
                self.fi[j] += hit[j]
        if self.scans > 2*min(self.dp) or self.scans > 1+2*min(self.fi):
            raise ArithmeticError("binary price failed")

    def report(self):
        return dict(optimum=min(self.dp), defer=self.scans, static=min(self.fi),
                    exposed=self.contacts, both=sum(self.fi)-self.contacts)


class _Replay(_Partition):
    """Recompute nominal labels, their sums and all arc charges from full rank snapshots."""
    def __init__(self, *args, log):
        self.owners = [], []
        self.pairs = {}, {}
        self.log = log
        super().__init__(*args)

    def corner(self, k):
        if not super().corner(k):
            return False
        for side, axis in enumerate(self.axes):
            if k >= axis.n:
                continue
            counts = Counter(v for t in self.axes[1-side].tapes for v in t.seen)
            eligible = [v for v in axis.tapes[k].seen if counts[v]]
            first, popular = (None, None)
            if eligible:
                first = eligible[0]
                popular = max(eligible, key=counts.get)
            self.owners[side].append((first, popular))
            if self.owners[side] != self.meet.buckets["joint"][side].keys:
                raise ArithmeticError("unexpected joint owners")
            if first != popular:
                self.pairs[side].setdefault(frozenset((first, popular)), Pair(first, popular))
        return True

    def strip(self, side, k):
        self.previous = -1
        if not super().strip(side, k):
            return False
        exposed = {v: i for i, v in enumerate(self.axes[side].tapes[k].seen)}
        for pair in self.pairs[1-side].values():
            pair.expose(exposed)
        return True

    def candidate(self, other, tape):
        owners = self.owners[1-self.meet.side]
        deficit = sum(a not in tape.seen and b not in tape.seen for a, b in owners)
        if deficit != self.meet.uncovered["joint"]:
            raise ArithmeticError("union price")
        j = super().candidate(other, tape)
        if j <= self.previous:
            raise ArithmeticError("candidate repeated")
        for skipped in range(self.previous+1, min(j, other.used)):
            if (other.closed[skipped] is None
                    and tape.seen.keys().isdisjoint(other.tapes[skipped].seen)):
                raise ArithmeticError("missed obligation")
        self.previous = j
        return j

    def finish(self, complete):
        if not complete:
            raise ArithmeticError("exact replay assumes a full result")
        for shore in self.pairs:
            for pair in shore.values():
                self.log.update(pair.report())
                self.log["arcs"] += 1
        result = super().finish(complete)
        if (result.get("arcs", 0) != self.log["arcs"]
                or result.get("cross_scans", 0) != self.log["defer"]):
            raise ArithmeticError("binary schedule mismatch")
        return result


def oracle(graph, left, right, *, fraction, inverse, width, compressed, history=None):
    log = Counter()
    runner = partial(_Replay, log=log)
    join = partial(_Union, compressed=compressed, policy=guard, observe=history,
                   choice=factory("defer"), jump=True)
    trial = _play(graph, left, right, fraction, width, "packed", False, inverse, None, runner, join)
    return trial, log
