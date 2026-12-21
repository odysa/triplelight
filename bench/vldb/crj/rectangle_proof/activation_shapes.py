"""Shared labels, private labels, and an obstacle to one pointer per label."""
from .retire_checks import bridge
from .walks import Snapshot


def private(n, hubs=1, short=False):
    # s_i -> x_i -> H_g -> y_j -> t_j. The short family removes y_j.
    if not 1 <= hubs <= n:
        raise ValueError("invalid hub count")
    left = [(hubs + 2 * n + i, 1) for i in range(n)]
    right = [(hubs + 3 * n + j, 1) for j in range(n)]
    edges = [(s, hubs + i) for i, (s, _) in enumerate(left)]
    edges.extend((hubs + i, g) for i in range(n) for g in range(hubs))
    for j, (t, _) in enumerate(right):
        g = j * hubs // n
        if short:
            edges.append((g, t))
        else:
            edges.append((g, hubs + n + j))
            edges.append((hubs + n + j, t))
    return Snapshot(range(hubs + 4 * n), edges), left, right


def barrier(n):
    # g=0, D=1. The private predecessors of g precede A in reverse.
    a = 2 * n + 2
    left = [(a + 1 + i, 1) for i in range(n)]
    right = [(a + n + 1 + j, 1) for j in range(n)]
    edges = [(s, a) for s, _ in left] + [(a, 0), (0, right[0][0])]
    edges.extend((v, 0) for v in range(2, a))
    for t, _ in right[1:]:
        edges.extend(((1, t), (a, t)))
    return Snapshot(range(a + 2 * n + 1), edges), left, right


def shape(name, n):
    if name == "shared":
        return bridge(n), 6 * n
    if name == "private":
        return private(n), 6 * n
    if name == "delayed":
        return private(n, short=True), 4 * n
    if name == "barrier":
        return barrier(n), 5 * n - 1
    if name == "split":
        return private(n, hubs=2), 7 * n if n >= 8 else None
    raise ValueError("unknown positive fixture")
