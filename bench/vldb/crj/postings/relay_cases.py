"""Ordered DAG families for the stronger and the fixed-helper comparators."""
from ..oracle.graph import Graph
from ..workloads.families import Graph as Builder


def _graph(g):
    return Graph(range(1, g.next_id), list(g.edges))


def tight(k, interval):
    """The last direct event coincides with a decisive scheduled helper."""
    if min(k, interval) < 1:
        raise ValueError("positive scale and pacing required")
    g = Builder()
    blockers = g.fresh(interval*k)
    h, s = g.fresh(2)
    a, b = g.fresh(interval*k-1), g.fresh(k-1)
    t, = g.fresh(1)
    g.edges.update((s, v) for v in [h, *a, t])
    g.edges.update((h, v) for v in [*b, t])
    g.edges.update((v, t) for v in blockers)
    g.edges.update((v, blockers[0]) for v in g.fresh(k))
    return _graph(g), [(s, t)]


def vertex_cover(n, edges, k):
    """Encode minimum Vertex Cover using just first non-seed auxiliaries."""
    m = len(edges)
    if not (m and 1 <= k <= n and all(0 <= i < j < n for i, j in edges)):
        raise ValueError("expected ordered edges on range(n) and 1 <= k <= n")
    fee = 4*m+1
    length = fee*k+4*m+1
    bound = m*length + fee*k + 4*m
    g = Builder()
    incoming, hard = g.fresh(fee-1), g.fresh(bound+1)
    bs, starts = g.fresh(m), g.fresh(m)
    leaves = g.fresh(length-1)
    targets, private = g.fresh(n), g.fresh(m)
    g.edges.update((v, t) for v in incoming for t in targets)
    g.edges.update((v, t) for v in hard for t in private)
    rows = []
    for (i, j), a, b, u in zip(edges, starts, bs, private, strict=True):
        g.edges.update((a, v) for v in [b, *leaves[1:], targets[i], u])
        g.edges.update((b, v) for v in [*leaves, targets[j], u])
        rows.extend(((a, u), (a, targets[i]), (b, targets[j])))
    return _graph(g), rows, bound


def restart(n):
    """If pace restarted every pivot, the common helper would never get a step."""
    if n < 2:
        raise ValueError("need at least two roots")
    g = Builder()
    blockers = g.fresh(2*n+1)
    h, = g.fresh(1)
    sources, targets = g.fresh(n), g.fresh(n)
    g.edges.update((s, h) for s in sources)
    g.edges.update((s, t) for s in [*sources, *blockers, h] for t in targets)
    return _graph(g), [(s, t) for s in sources for t in targets]
