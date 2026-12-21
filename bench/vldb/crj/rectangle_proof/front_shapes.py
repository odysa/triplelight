"""Expensive historical supports hidden behind an already decided prefix."""
from .walks import Snapshot


def settled(n, *, late=False):
    """Append an optional second block after a large already settled square."""
    if n < 4 or n % 2:
        raise ValueError("use an even width at least four")
    m = n//2 if late else 0
    d = 3*n if late else 2*n
    q = 0
    h, z, j, k = range(d+1, d+5)
    width = n+1+m
    left = list(range(k+1, k+1+width))
    right = list(range(k+1+width, k+1+2*width))
    edges = [(h, q), (q, h), (left[n], q), (q, right[n])]
    for v in range(1, d+1):
        edges.extend(((q, v), (v, q)))
    for a, b in zip(left[:n], right[:n]):
        edges.extend(((a, h), (h, b)))
    if late:
        for a, b in zip(left[:n+1], right[:n+1]):
            edges.extend(((a, j), (k, b)))
        for a, b in zip(left[n+1:], right[n+1:]):
            edges.extend(((a, z), (a, k), (j, b), (z, b)))
    return Snapshot(range(right[-1]+1), edges), dict.fromkeys(left, 1), dict.fromkeys(right, 1)


def prices(n, late):
    return (17*n+2, 10*n+4) if late else (10*n+2, 6*n+2)
