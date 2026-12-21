"""Adversarial graph families for delayed and paid-only witness promotion."""
from .walks import Snapshot


def _width(n):
    if n % 3 or n < 9:
        raise ValueError("use n=3a with a>=3")
    return n // 3


def decoy(n, atypical=9):
    """A single row prefers a witness unavailable to almost every other row."""
    a = _width(n)
    if not 0 < atypical < n:
        raise ValueError("missing atypical row")
    b, h, c = 1, 2, 3
    sources = list(range(5 * n, 6 * n))
    targets = list(range(6 * n, 7 * n))
    edges = []
    for i, (s, t) in enumerate(zip(sources, targets, strict=True)):
        x, y = 3 * n + i, 4 * n + i
        edges.extend(((s, x), (x, b if i == atypical else h), (x, c), (y, t)))
        if i < a:
            edges.extend(((b, y), (h, y)))
        else:
            edges.append((c, y))
    edges.extend((p, v) for p in range(4, 3 * n) for v in (b, h, c))
    edges.extend((3 * n, d) for d in range(7 * n, 10 * n))
    return Snapshot(range(1, 10 * n), edges), sources, targets, 7 * n + a


def cached(n):
    """All reusable interior proposals are visible before the corresponding pivot."""
    a = _width(n)
    h, c = 1, 2
    sources = list(range(5 * n, 6 * n))
    targets = list(range(6 * n, 7 * n))
    edges = [(p, v) for p in range(3, 3 * n) for v in (h, c)]
    edges.extend((sources[0], d) for d in [h, c, *range(7 * n, 8 * n)])
    for i in range(1, n):
        x = 3 * n + i
        edges.extend(((sources[i], x), (x, h), (x, c)))
    edges.append((h, targets[0]))
    for j in range(1, a + 1):
        y = 4 * n + j
        edges.extend(((h, y), (y, targets[j])))
    edges.extend((c, t) for t in targets[a + 1:])
    return Snapshot(range(1, 8 * n), edges), sources, targets, 4 * n - 2 + 5 * a


def threshold(n):
    """Discarding retired supports changes which dense label locks first."""
    if n % 6 or n < 12:
        raise ValueError("use n=6a with a>=2")
    a = n // 6
    c, p, h, b = 1, 2, 3, 4
    sources = list(range(5 * n, 6 * n))
    targets = list(range(6 * n, 7 * n))
    edges = [(c, p)]
    for i, (s, t) in enumerate(zip(sources, targets, strict=True)):
        x, y = 3 * n + i, 4 * n + i
        edges.extend(((s, x), (x, c), (x, b if i == 0 else h), (y, t)))
        if i < 2 * a:
            edges.extend(((b, y), (h, y)))
        elif i < 3 * a:
            edges.extend(((p, y), (h, y)))
        elif i < 4 * a:
            edges.append((c, y))
    edges.extend((d, v) for d in range(5, 3 * n) for v in (c, h, b))
    edges.extend((3 * n, d) for d in range(7 * n, 10 * n))
    return Snapshot(range(1, 10 * n), edges), sources, targets


def worlds(n, length):
    """A hidden edge exchange switches the last row from a hub to a long dead arm."""
    padding = 2 * length + 2 * n
    offset = 3 + padding
    sources = list(range(offset + 2 * n, offset + 3 * n))
    targets = list(range(offset + 3 * n, offset + 4 * n))
    swap = offset + 4 * n
    common = [(i, 1) for i in range(3, offset)]
    common.extend((offset, z) for z in range(swap + 1, swap + 1 + 2 * n))
    common.extend((2, z) for z in range(swap + 1 + 2 * n, swap + 1 + 2 * n + length))
    for i, (s, t) in enumerate(zip(sources, targets, strict=True)):
        x, y = offset + i, offset + n + i
        common.extend(((s, x), (1, y), (y, t)))
        if i < n - 1:
            common.append((x, 1))
    for dead in (False, True):
        extra = [(offset + n - 1, 1 + int(dead)), (swap, 2 - int(dead))]
        yield common + extra, sources, targets
