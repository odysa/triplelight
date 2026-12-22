"""Logical cost panel for sparse nonzero growth on dense path demand."""
from collections import Counter
from itertools import product
import json

from .guarded_graph import fixture
from .lifetime_activation import Activation
from .lifetime_sparse import Profile, run
from .lifetime_sparse_factors import _Trace, _compile


def _hub(n):
    yield 0, 0, 1, 1
    for j in range(1, n):
        yield 0, j, int(j > 1), 1
    for i in range(1, n):
        yield i, 0, 1, int(i > 1)


def _price(n, points, width=None):
    solver = Activation(n, n, points)
    stats = Counter()
    peak = solver.exact(stats=stats)
    if not solver.possible(peak, width=width) or solver.possible(peak-1, width=width):
        raise ArithmeticError("uncertified price")
    return dict(side=n, cells=n*n, q=len(solver.points), peak=peak,
                partitions=len(solver.ranges())-1, stats=stats)


def generated(n):
    row = _price(n, _hub(n))
    if row["peak"] != 2*n-1:
        raise ArithmeticError("hub price")
    row["paired_events"] = 4*n-2
    return row


def synthetic(n, reverse):
    def points():
        for i in range(n):
            yield i, n-1-i if reverse else i, 1, 1

    row = _price(n, points())
    if row["peak"] != (n+1 if reverse else 2):
        raise ArithmeticError("permutation price")
    return row


def _job(n, mode):
    ids = range(1, n+1)
    if mode == "ring":
        edges = {(x, x % n+1) for x in ids}
        targets = ids
    elif mode == "hub":
        targets = range(n+2, 2*n+2)
        edges = {(x, n+1) for x in ids} | {(n+1, x) for x in targets}
    elif mode == "bridge":
        targets = range(3*n+2, 4*n+2)
        edges = set()
        for i in ids:
            x, y, h = i+n, i+2*n, 3*n+1
            edges.update(((i, x), (x, h), (h, y), (y, i+h)))
    else:
        raise ValueError("unknown path mode")
    graph = fixture(edges, [], [])[0]
    pairs = [(i, j, (1+i % 3)*(1+j % 5)) for i, j in product(ids, targets)]
    job, free = _compile(graph, pairs, "Raw", False)
    if free:
        raise ArithmeticError("expected positive path")
    return job, pairs


def _paths(n, mode):
    job, pairs = _job(n, mode)
    ref, trial = _Trace(job), _Trace(job)
    points = []
    for i, j in ref.grid.positions():
        a, b = ref.pay(i, j)[:2]
        if a+b:
            points.append((i, j, a, b))
    if mode == "hub" and points != list(_hub(n)):
        raise ArithmeticError("hub profile")
    run(trial.grid, trial.pay, 0)
    count = ref.complete()
    if count != sum(v for _, _, v in pairs) or count != trial.complete() or ref.trace != trial.trace:
        raise ArithmeticError("changed paid history")
    row = _price(n, points, width=min(n, 7))
    if not row["peak"] <= trial.peak <= 2*row["peak"]:
        raise ArithmeticError("wrong dense comparison")
    if n <= 5:
        fees = {k: v[1:3] for k, v in ref.trace.items()}
        if row["peak"] != Profile(ref.grid, fees, ((0,)*n, (0,)*n)).oracle():
            raise ArithmeticError("downset mismatch")
    row.update(mode=mode, paired_events=len(ref.engine.log), row=ref.peak, balance=trial.peak,
               weighted=count)
    return row


if __name__ == "__main__":
    paths = [_paths(n, mode) for mode in ("hub", "bridge", "ring")
             for n in (2, 3, 5, 16, 127)]
    report = dict(paths=paths, generated_hub=generated(32_768),
                  diagonal=synthetic(4_096, False), reverse=synthetic(32_768, True))
    print(json.dumps(report, indent=2))
