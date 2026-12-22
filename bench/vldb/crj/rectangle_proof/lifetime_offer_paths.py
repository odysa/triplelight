"""An unbounded strict local-choice loss, realized by ordered paired BFS."""
from itertools import product
from math import isqrt

from .guarded_graph import fixture
from .lifetime_offers import ReleaseOrders
from .lifetime_sparse import Profile, run
from .lifetime_sparse_factors import _Trace, _compile


def _graph(n, length):
    r = isqrt(n*length-1)+1
    if n < 2 or length <= r:
        raise ValueError("need disjoint dummy fan larger than the source clique")
    drops = tuple(range(3, r+3))
    fan = tuple(range(r+3, r+length+2))
    hub = r+length+2
    targets = range(hub+1, hub+n+2)
    edges = set(product((1,), drops+(hub,)))
    edges.update(((2, hub), (targets[0], targets[-1]+1)))
    edges.update(product(drops, drops))
    edges.update(product(fan+(hub,), targets[1:]))
    demands = [(s, t, (s+1)*(1+j % 5)) for s in (1, 2) for j, t in enumerate(targets)]
    graph = fixture(edges, [], [])[0]
    task, free = _compile(graph, demands, "Raw", False)
    if free:
        raise ArithmeticError("expected positive-length path only")
    return task, r, len(edges), 5*sum(1+j % 5 for j in range(1, n+1))


def priced(n, length):
    task, r, size, total = _graph(n, length)
    greedy, columns, plain = [_Trace(task) for _ in range(3)]
    solver = ReleaseOrders(greedy.grid)
    observations = {}
    strict = 0
    for expected in greedy.grid.positions():
        moves = solver.tolls(observations)
        item = min(moves, key=lambda p: moves[p].ratio)
        if item != expected:
            raise ArithmeticError("greedy escaped")
        if len(moves) > 1:
            other = moves[1, 0]
            if moves[item].ratio >= other.ratio:
                raise ArithmeticError("decision depends on ties")
            strict += 1
        observations[item] = greedy.pay(*item)[:4]
    for j in range(n+1):
        for i in (0, 1):
            columns.pay(i, j)
    run(plain.grid, plain.pay, 0)
    for trial in (greedy, columns, plain):
        if (trial.complete() != total or trial.trace != greedy.trace
                or len(trial.engine.log) != 2*n*length+4):
            raise ArithmeticError("weighted answer or per-cell events changed")
    fees = {p: record[1:3] for p, record in greedy.trace.items()}
    profile = Profile(greedy.grid, fees, ((0, 0), (0,)*(n+1)))
    p = profile.oracle()
    if (columns.peak != p or p != r+length+2 or strict != n
            or greedy.peak != r+1+n*length or plain.peak > 2*p):
        raise ArithmeticError("wrong physical charges")
    return dict(cols=n+1, fan=length, clique=r, edges=size, events=len(greedy.engine.log),
                count=total, greedy=greedy.peak, base=plain.peak, opt=p, strict=strict,
                stats=solver.stats)
