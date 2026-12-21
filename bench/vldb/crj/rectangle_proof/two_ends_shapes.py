"""Synthetic ordered products for mixed suffixes and two-ended probes."""
from .activation_shapes import private
from .walks import Snapshot


def mixed(n, *, dense):
    """The clustered and sparse direct/first-arrival controls in strip order."""
    if n < 5 or not n % 2:
        raise ValueError("use an odd width of at least five")
    if dense:
        half = n//2
        rows, x = range(1, n+1), n+1
        padding = range(n+2, n+half+1)
        clique = range(n+half+1, 2*n+half+1)
        columns = range(2*n+half+1, 3*n+half+1)
        edges = [(v, w) for v in (1, *clique) for w in clique]
        edges.extend((s, x) for s in rows[2::2])
        predecessors = [*rows[1::2], x, *padding, clique[-1]]
    else:
        rows, x = range(2, n+2), n+2
        columns = range(4*n+4, 5*n+4)
        edges = [(2, w) for w in range(n+3, 4*n+4)]
        edges.extend((s, x) for s in rows[1:-1])
        predecessors = [1, rows[-1], x, n+6]
    edges.extend((v, t) for v in predecessors for t in columns)
    vertices = {v for edge in edges for v in edge}
    return Snapshot(vertices, edges), dict.fromkeys(rows, 1), dict.fromkeys(columns, 1)


def hubs(n, k):
    graph, left, right = private(n, hubs=k)
    return graph, dict(left), dict(right)
