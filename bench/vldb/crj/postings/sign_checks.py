"""Exhaust small stronger sign models and replay explicit separation witnesses."""
from collections import Counter
from itertools import product
import json

from ..oracle.graph import Graph
from ..workloads.families import Graph as Builder
from .signs import MODELS, PRICES, Problem


def _graph(g, target, budget):
    g.edges.update((v, target) for v in g.fresh(budget+1))
    return Graph(range(1, g.next_id), list(g.edges))


def ring(k, length, *, chain=False):
    if not 2 <= k or length < 1:
        raise ValueError("use at least two sources and one private step")
    g = Builder()
    sources = g.fresh(k)
    t, = g.fresh(1)
    g.path(sources)
    if not chain:
        g.edges.add((sources[-1], sources[0]))
    for h in sources:
        g.path([h, *g.fresh(length)])
    full = 2*k*(length+1)
    return _graph(g, t, k*full), [(h, t) for h in sources]


def common(k, length):
    if k < 1 or length < 1:
        raise ValueError("empty components")
    g = Builder()
    left, right = g.fresh(k), g.fresh(k)
    z, t = g.fresh(2)
    for a, b in zip(left, right):
        g.edges.update(((a, b), (b, a), (a, z), (b, z)))
    g.path([z, *g.fresh(length)])
    shared = 2*length+1
    return _graph(g, t, shared+k*(shared+9)), [(s, t) for s in [*left, *right, z]]


def both_axes():
    g = Graph(range(6), [(0, 1), (1, 2), (2, 0), (3, 5), (5, 4), (4, 3)])
    return g, [(0, 3), (1, 4), (2, 5)]


def _verify(best, postings, counts):
    expected = {m: [a*postings+b*e for a, b in PRICES] for m, e in zip(MODELS, counts, strict=True)}
    if best != expected:
        raise ArithmeticError((best, expected))


def separation():
    results = {}
    for chain in (False, True):
        g, rows = ring(2, 1, chain=chain)
        best, count = Problem(g, rows, True, False, 4).optimize()
        if chain:
            _verify(best, 7, [10, 10, 7, 10, 10, 7])
        else:
            _verify(best, 8, [16, 9, 8, 16, 9, 8])
        results["path" if chain else "ring"] = dict(costs=best, vectors=count)
    g, rows = common(1, 1)
    best, count = Problem(g, rows, True, False, 2).optimize()
    _verify(best, 9, [15, 13, 9, 9, 9, 9])
    results["common"] = dict(costs=best, vectors=count)
    g, rows = both_axes()
    best, count = Problem(g, rows, True, False, 1).optimize()
    results["both_axes"] = dict(costs=best, vectors=count)
    return results


def explicit():
    examples = []
    for k, length in ((2, 2), (3, 4), (5, 6)):
        g, rows = ring(k, length)
        plan = Problem(g, rows, True, False, 1)
        full = 2*k*(length+1)
        x = {key: int(key[0] == "f") for key in plan.profiles}
        x["f", rows[0][0]] = full
        u, e, modes = plan.inspect(x)
        if u != full or e != full+k-1 or "component" not in modes or "chronology" in modes:
            raise ArithmeticError("ring witness disagreement")
        g, rows = common(k, length)
        plan = Problem(g, rows, True, False, 4)
        z = 2*length+1
        x = {key: 3*int(key[0] == "f") for key in plan.profiles}
        x["f", rows[-1][0]] = z
        joint, actual, modes = plan.inspect(x)
        if joint != z+6*k or actual != joint or modes != {"simultaneous", "coupled", "combined"}:
            raise ArithmeticError("joint witness disagreement")
        examples.append(dict(k=k, length=length, ring_deliveries=e, ring_postings=u, simultaneous=actual))
    return examples


def exhaustive(n, rows):
    arcs = list(product(range(n), repeat=2))
    stats = Counter()
    for mask in range(1 << len(arcs)):
        graph = Graph(range(n), [e for i, e in enumerate(arcs) if mask >> i & 1])
        for plus, inverse, width in product((False, True), (False, True), (1, 4)):
            opt, count = Problem(graph, rows, plus, inverse, width).optimize()
            stats["instances"] += 1
            stats["vectors"] += count
            for m in MODELS[1:]:
                stats[m] += opt[m][1] < opt["chronology"][1]
    return dict(stats)


def audit():
    return dict(models=MODELS, prices=PRICES, costs=separation(), explicit=explicit(),
                diagonals=exhaustive(2, [(0, 0), (1, 1)]),
                shared=exhaustive(3, [(0, 2), (1, 2)]))


if __name__ == "__main__":
    print(json.dumps(audit(), indent=2, sort_keys=True))
