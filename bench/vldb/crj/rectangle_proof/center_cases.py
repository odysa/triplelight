"""Hidden suffixes and adverse demand orders for the paired center experiment."""
from collections import Counter

from .walks import Snapshot


def shortcut(d, hidden):
    """One hidden crossing at equal root-list degrees and identical prefixes."""
    if d < 1:
        raise ValueError("positive number of private vertices required")
    s = 2
    t = s + d + 1
    a, b = t + d + 1, t + d + 2
    x, y = s + d, t + d
    arcs = [(s + i, s + i + 1) for i in range(d)]
    arcs.extend((t + i + 1, t + i) for i in range(d))
    arcs.extend(((x, 1), (1, y)))
    arcs.extend(((x, y), (a, b)) if hidden else ((x, b), (a, y)))
    degree = Counter(u for u, _ in arcs), Counter(v for _, v in arcs)
    return Snapshot(range(1, b + 1), arcs), {s: 1}, {t: 1}, degree


def trap(length, collision):
    """Three expensive negative cells, one early intersection and a distractor."""
    if length < 3:
        raise ValueError("use an arm length >= 3")
    edges = [(2, 6)]
    next_id = 7

    def chain(v, k, reverse):
        nonlocal next_id
        for _ in range(k):
            edges.append((next_id, v) if reverse else (v, next_id))
            v = next_id
            next_id += 1

    chain(1, length - collision, False)
    if collision:
        edges.append((7, 4))
    chain(5, length, True)
    chain(6, length - 1, False)
    chain(2, length - 1, True)
    graph = Snapshot(range(1, next_id), edges)
    return graph, dict.fromkeys([1, 2, 3], 1), dict.fromkeys([4, 5, 6], 1)


def matrix(n, mask):
    nodes = range(1, n + 1)
    return Snapshot(nodes, [(u, v) for u in nodes for v in nodes
                            if mask >> ((u - 1) * n + v - 1) & 1])



def upper(n, d):
    """The seed succeeds. A negative diagonal spends the full trial allowance."""
    if d < 1 or n < 3:
        raise ValueError("need three active roles and positive depth")
    # Extra leaves appear first at both ends of the seed path.
    roots = list(range(1, n + 1))
    targets = list(range(n + 1, 2 * n + 1))
    u, v, w = range(2 * n + 1, 2 * n + 4)
    edges = [(1, u), (1, v), (w, targets[0]), (2, targets[0]), (2, targets[2])]
    start = 2 * n + 4

    def path(a, length, *, reverse=False):
        nonlocal start
        for _ in range(length):
            edges.append((start, a) if reverse else (a, start))
            a, start = start, start + 1
        return a

    last = path(1, 2 * d + 1)
    edges.append((last, targets[0]))
    path(targets[1], d + 2, reverse=True)
    path(targets[2], d)
    path(targets[2], d + 1, reverse=True)
    return Snapshot(range(1, start), edges), dict.fromkeys(roots, 1), dict.fromkeys(targets, 1)


def lower(n, active):
    """A balanced depth-one block followed by empty roles."""
    if not 2 <= active <= n:
        raise ValueError("invalid active width")
    roots = list(range(2, n + 2))
    targets = list(range(n + 2, 2 * n + 2))
    edges = []
    for i in range(active):
        x, y = 2 * n + 2 + i, 3 * n + 2 + i
        edges.extend(((roots[i], x), (x, 1), (1, y), (y, targets[i])))
    return Snapshot(range(1, 4 * n + 2), edges), dict.fromkeys(roots, 1), dict.fromkeys(targets, 1)
