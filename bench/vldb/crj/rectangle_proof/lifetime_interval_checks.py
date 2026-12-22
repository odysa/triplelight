"""Exact graph prices compared to raw tapes and independent request search."""
from collections import Counter
from itertools import product, permutations
import json
from random import Random

from .guarded_graph import fixture
from .lifetime_chains_checks import _need
from .lifetime_cut_checks import _value
from .lifetime_intervals import Intervals
from .lifetime_signals import Signals
from .lifetime_sparse import Demand, Profile
from .lifetime_sparse_factors import _compile, _Trace
from .lifetime_typical_checks import _profiles


def _finite():
    st = Counter()
    rng = Random(2503)
    for m, n in product(range(1, 4), repeat=2):
        possible = list(product(range(m), range(n)))
        for mask in product((0, 1), repeat=m*n):
            try:
                d = Demand(m, n, [p for p, bit in zip(possible, mask) if bit])
            except ValueError:
                continue
            st["supports"] += 1
            for p in _profiles(d, rng):
                graph = Intervals(p)
                k, order = graph.solve(stats=st)
                _need(p.oracle() == k == _value(p, order), "interval price")
                st["profiles"] += 1
                st["groups"] += len(graph.amounts)
                st["units"] += sum(graph.amounts)
    return dict(st)


def _width(arcs, pi):
    seen = set()
    width = 0
    for i in pi:
        seen.add(i)
        boundary = {v for u, v in arcs if v in seen and u not in seen}
        width = max(width, len(boundary))
    return width


def _bfs(model, order, p):
    edges, left, right = model.factors()
    graph = fixture(edges, [], [])[0]
    targets = dict(right)
    demands = [(x, targets[t], 1) for x, t in left]
    job, skip = _compile(graph, demands, "Raw", False)
    _need(skip == 0 and set(job[-1].positions()) == p.steps.keys(), "raw roles")
    worker = _Trace(job)
    for cell in order:
        a, b, *_ = worker.pay(*cell)
        _need((a, b) == p.steps[cell], "unexpected arrival")
    _need(worker.complete() == 0, "unexpected positive")
    return worker.peak


def _signals(n, arcs, stats, *, scan=True):
    model = Signals(n, arcs)
    p = model.price()
    rep = Intervals(p)
    _need(all(len(line) <= 3 for axis in (model.d.rows, model.d.cols) for line in axis),
          "excessive degree")
    _need(rep.amounts == [1]*(3*n), "wrong vertices")
    required = {(i, 2*n+j) for i, j in model.forward}
    required.update((2*n+j, i) for j, i in model.backward)
    actual = {(x, y) for x, i in model.group.items() for y, j in model.group.items()
              if rep.incoming[j] >> i & 1}
    _need(actual == required, ("unexpected dependency", arcs, actual ^ required))
    optimum, best = min((_width(arcs, pi), pi) for pi in permutations(range(n)))
    order = rep.schedule(model.lift(best))
    _need(_value(p, order) == optimum+2, "witness mismatch")
    stats["digraphs"] += 1
    if scan:
        k, chosen = rep.solve(stats=stats)
        _need(k == optimum+2 == _value(p, chosen), "minimum mismatch")
        for attempt in (order, chosen, list(model.d.positions())):
            _need(_bfs(model, attempt, p) == _value(p, attempt), "price mismatch")
            stats["paired"] += 1
        stats["solved"] += 1


def _small():
    stats = Counter()
    for n in range(1, 5):
        arcs = list(permutations(range(n), 2))
        for mask in range(1 << len(arcs)):
            entries = [e for k, e in enumerate(arcs) if mask >> k & 1]
            _signals(n, entries, stats, scan=n <= 3 or mask % 65 == 0)
    return dict(stats)


def _wide(copies):
    amount = 1 << 40
    fees = {}
    for i in range(0, 2*copies, 2):
        fees[i, i+1] = amount, amount
        fees[i+1, i] = amount, amount
        fees[i+1, i+1] = 0, 0
    d = Demand(2*copies, 2*copies, sorted(fees))
    p = Profile(d, fees, ((0,)*(2*copies),)*2)
    st = Counter()
    rep = Intervals(p)
    k, order = rep.solve(stats=st)
    _need(k == 3*amount == _value(p, order), "multiplicity")
    return dict(groups=len(rep.amounts), units=sum(rep.amounts), peak=k, **st)


if __name__ == "__main__":
    print(json.dumps(dict(small=_finite(), wide=_wide(1024), signals=_small()),
                     sort_keys=True, indent=2))
