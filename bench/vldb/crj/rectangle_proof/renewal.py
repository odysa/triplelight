"""Refresh a column's witness only on a cached deep encounter."""
from collections import defaultdict
from dataclasses import dataclass
from random import Random

from .activation import Activated, _ActivatedSweep
from .ranked import Ranked, _RankSweep
from .retirement import _run


@dataclass(frozen=True)
class Opportunity:
    row: int
    witnesses: frozenset
    transfer: int


class _Observed(_ActivatedSweep):
    def __init__(self, *args, observations, **kwargs):
        super().__init__(*args, **kwargs)
        self._observations = observations

    def _roster(self, columns, opened):
        self._tracked = {self._left[s].first for s in opened}
        return super()._roster(columns, opened)

    def _decide(self, s, t):
        before = self._result.events
        answer = super()._decide(s, t)
        if self._result.events == before:
            right = self._right[t].reached
            witnesses = frozenset(self._left[s].reached & right)
            if not witnesses or not answer:
                raise ArithmeticError("cached opportunity is not a positive meeting")
            transfer = 1 + len(self._tracked & right)
            self._observations[t].append(Opportunity(s, witnesses, transfer))
        return answer


def opportunities(graph, sources, targets, *, plus=True, inverse=False, trace=None, decisions=None):
    """Offline audit only. This can materialize quadratically many opportunities."""
    observations = defaultdict(list)
    result = _run(_Observed, Activated(), graph, sources, targets, model="meeting",
                  plus=plus, inverse=inverse, trace=trace, decisions=decisions, symmetric=True,
                  threshold=1, pivots=0, observations=observations)
    if result.cached_deep != sum(map(len, observations.values())):
        raise ArithmeticError("uncounted deep meetings")
    return result, dict(observations)


def evaluate(graph, sources, targets, *, seed, plus=True, inverse=False,
             guard=None, trace=None, decisions=None, choices=None, budget=None):
    """Online run. An optional choice log records only actual cached misses."""
    if guard not in (None, "universal", "dense"):
        raise ValueError("unknown reverse quorum")
    rng = Random(seed)

    def choose(s, t, left, right):
        common = sorted(left & right)
        vertex = common[rng.randrange(len(common))]
        if choices is not None:
            choices.append((s, t, vertex))
        return vertex

    return _run(_RankSweep, Ranked(), graph, sources, targets, model="meeting",
                plus=plus, inverse=inverse, budget=budget, trace=trace,
                decisions=decisions, prefix=False, guard=guard, choose=choose)
