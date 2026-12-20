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

def fan(n):
    """A principal meets too soon to become useful to the next pair."""
    if n < 4:
        raise ValueError("need n >= 4")
    g = Builder()
    s, h, b = g.fresh(3)
    distractions = g.fresh(n)
    u, t, p = g.fresh(3)
    g.edges.update(((s, h), (s, b), (h, u), (u, t), (u, p)))
    g.edges.update((b, v) for v in g.fresh(n))
    g.edges.update((v, t) for v in distractions)
    return _graph(g), [(h, p), (s, t)]


def binary(k):
    """In- and out-degree two. Both frontiers spend a level on private trees."""
    if not 2 <= k <= 16:
        raise ValueError("generator supports 2 <= k <= 16")
    g = Builder()
    back, = g.fresh(1)
    path = g.fresh(2*k+1)
    s, h, t = path[0], path[1], path[-1]
    p, front = g.fresh(2)
    g.path(path)
    g.edges.update(((path[-2], p), (s, front), (back, t)))
    for root, reverse in ((front, False), (back, True)):
        level = [root]
        for _ in range(k-2):
            children = g.fresh(2*len(level))
            for i, child in enumerate(children):
                parent = level[i//2]
                g.edges.add((child, parent) if reverse else (parent, child))
            level = children
    return _graph(g), [(h, p), (s, t)]


def hidden(d, length, winner):
    """All candidate chains differ only at their final private edge."""
    if not 0 <= winner < d <= length or d < 2:
        raise ValueError("need 0 <= winner < d <= length and d >= 2")
    g = Builder()
    s, t, z, sink = g.fresh(4)
    g.edges.add((z, sink))
    g.edges.update((u, t) for u in g.fresh(d*(2*length+1)))
    helpers = g.fresh(d)
    for i, h in enumerate(helpers):
        g.edges.add((s, h))
        chain = g.fresh(length)
        g.path([h, *chain])
        g.edges.add((chain[-1], t if i == winner else sink))
    return _graph(g), [(h, z) for h in helpers] + [(s, t)]


def dense(n, *, decoy=False):
    """A quadratic separation in vertex count with only two requests."""
    if n < 2:
        raise ValueError("need n >= 2")
    g = Builder()
    if decoy:
        leaf, = g.fresh(1)
    s, h, b = g.fresh(3)
    front, leaves, back, sources = (g.fresh(n) for _ in range(4))
    u, v, w, t, p = g.fresh(5)
    g.path([s, h, u, v, w, t])
    if decoy:
        g.edges.add((s, leaf))
    g.edges.update(((s, b), (w, p)))
    g.edges.update((b, c) for c in front)
    g.edges.update((c, x) for c in front for x in leaves)
    g.edges.update((x, c) for c in back for x in sources)
    g.edges.update((c, t) for c in back)
    return _graph(g), [(h, p), (s, t)]
