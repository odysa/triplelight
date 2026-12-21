"""An exact strip endpoint and a negative control for forgotten FIFO credit."""
from .walks import Snapshot


def unmatched(n, *, hub):
    if n < 3:
        raise ValueError("at least three targets required")
    sources = range(3*n, 4*n+1)
    targets = range(4*n+1, 5*n+1)
    root = sources[-1]
    edges = [(root, 0)]
    if hub:
        edges.extend((0, t) for t in targets)
    else:
        edges.extend((j, t) for j, t in enumerate(targets))
        edges.extend((root, x) for x in range(n, 3*n))
    return Snapshot(range(5*n+1), edges), dict.fromkeys(sources, 1), dict.fromkeys(targets, 1)


def prices(n, hub):
    return (2*n+2, 2*n+1, n) if hub else (6*n-2, 3*n+2, 1)
