"""Integer snapshots of the release shape families with independently derived totals."""
from .sparse_checks import fixture
from .walks import Snapshot


CASES = {
    "tall": ("hub", 31, 4),
    "wide": ("hub", 4, 31),
    "square": ("hub", 127, 127),
    "empty": ("empty", 127, 127),
    "mixed": ("mixed", 7, 1),
    "one-row": ("negative", 127, 127),
    "one-cell": ("overlap", 127, 127),
    "trap": ("trap", 102, 1),
    "outlier": ("outlier", 127, 127),
    "detour": ("detour", 127, 127),
    "long": ("hub", 32768, 4),
    "billion": ("hub", 32768, 32768),
    "billion-row": ("negative", 32768, 32768),
    "billion-cell": ("overlap", 32768, 32768),
    "billion-outlier": ("outlier", 32768, 32768),
    "billion-detour": ("detour", 32768, 32768),
    "interleaved": ("interleaved", 32768, 32768),
    "blocks": ("blocks", 48, 48),
}


def _blocks():
    labels = [block for block in [2, 1, 2, 0, 2, 3, 1, 3] for _ in range(6)]
    left = [(4 + i, 1 + i % 5) for i in range(48)]
    right = [(52 + i, 1 + i % 7) for i in range(48)]
    edges = [(s, 1 + i % 3) for i, (s, _) in enumerate(left)]
    edges.extend((g, t) for g, (t, _) in zip(labels, right) if g)
    count = sum(a * b for i, (_, a) in enumerate(left) for g, (_, b) in zip(labels, right)
                if g == 1 + i % 3)
    return (Snapshot(range(100), edges), left, right), (count, 1476, 1344)


def _interleaved(n):
    left = [(s + 1, 1) for s in range(n)]
    right = [(n + 1 + i, 1) for i in range(n)]
    edges = [(s, 0) for s, _ in left]
    rare = {4096 * j: 2 * n + j for j in range(1, 8)}
    edges.extend((rare.get(i, 0), t) for i, (t, _) in enumerate(right))
    return (Snapshot(range(2 * n + 8), edges), left, right), (n * (n - 7), 2 * n + 14, 7 * n)


def shape(name, reverse):
    tag, n, m = CASES[name]
    a = [1 + i % 3 for i in range(n)]
    b = [1 + i % 5 for i in range(m)]
    if tag == "blocks":
        (graph, left, right), expected = _blocks()
    elif tag == "interleaved":
        (graph, left, right), expected = _interleaved(n)
    elif tag in ("outlier", "detour", "overlap", "negative"):
        graph, left, right = fixture(n, tag)
        if tag == "negative":
            left = [(v, w) for (v, _), w in zip(left, a)]
            right = [(v, w) for (v, _), w in zip(right, b)]
            expected = sum(a[:-1]) * sum(b), 2 * n + 2, n
        elif tag == "overlap":
            left = [(v, 2) for v, _ in left]
            right = [(v, 3) for v, _ in right]
            expected = 6 * (n * n - 1), 4 * n - 3, 1
        elif tag == "detour":
            expected = n * n, 2 * n + 2, n
        else:
            expected = n * n, 3 * n - 1, n - 1
    else:
        left = [(i + 1, w) for i, w in enumerate(a)]
        right = [(n + i + 1, w) for i, w in enumerate(b)]
        active = left
        cost, hard = n + m, 0
        edges = [(0, t) for t, _ in right]
        if tag == "mixed":
            active, cost = left[3:4], 5
        if tag in ("empty", "trap"):
            active = left[:-1]
        if tag == "trap":
            chain = [n] + list(range(n + 2, 2 * n + 3))
            edges.extend(zip(chain, chain[1:]))
            cost, hard = 2 * n + 1, 1
        edges.extend((s, 0) for s, _ in active)
        graph = Snapshot(range(2 * n + 3 if tag == "trap" else n + m + 1), edges)
        expected = sum(w for _, w in active) * sum(b), cost, hard
    return ((graph, right, left) if reverse else (graph, left, right)), expected
