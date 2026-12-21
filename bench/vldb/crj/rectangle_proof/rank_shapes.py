"""Positive products with tunable witness overlap, ordering and dilution."""
from .walks import Snapshot


NAMES = ("split", "interleaved", "dilute", "trap", "alternating")


def complement(n, period):
    """Place local A proofs periodically, or at positive powers of two."""
    if n < 3 or period < 0 or period == 1:
        raise ValueError("need n >= 3 and a hub at column zero")
    a = 2 * n + 2
    left = [(a + 1 + n + i, 1) for i in range(n)]
    right = [(a + 1 + 2 * n + i, 1) for i in range(n)]
    edges = [(v, 0) for v in range(1, a + 1)]
    for i, ((s, _), (t, _)) in enumerate(zip(left, right)):
        y = a + 1 + i
        local = (i + 1) % period == 0 if period else i > 0 and i.bit_count() == 1
        edges.extend(((s, a), (a if local else 0, y), (y, t)))
    return (Snapshot(range(a + 1 + 3 * n), edges), left, right), 6 * n


def hubs(n, k, *, name="split", holes=0):
    if name not in NAMES or not 1 <= k <= n:
        raise ValueError("invalid hub family")
    if name in ("trap", "alternating") and k < 3:
        raise ValueError("traps require at least three hubs")
    if not 0 <= holes < n or holes and name != "dilute":
        raise ValueError("invalid dilution")
    left = [(k + 2 * n + i, 1) for i in range(n)]
    right = [(k + 3 * n + i, 1) for i in range(n)]
    omitted = {"trap": 0, "alternating": 1}.get(name)
    edges = []
    sizes = [0] * k
    for i in range(n):
        x = k + i
        y = k + n + i
        edges.extend(((left[i][0], x), (y, right[i][0])))
        if i < holes:
            edges.extend((x, k + n + j) for j in range(n))
        else:
            for h in range(k):
                if h == omitted and i:
                    edges.append((x, k + n + h))
                else:
                    edges.append((x, h))
        if name == "trap":
            g = 1 + (i - 1) * (k - 1) // (n - 1) if i else 0
        elif name == "alternating":
            g = i if i < 2 else (i - 2) % (k - 1) + 2
            if g == k:
                g = 0
        elif name == "interleaved":
            g = i % k
        else:
            g = i * k // n
        edges.append((g, y))
        sizes[g] += 1
    exact = None
    many = omitted is None and k >= 2 and min(sizes) >= 2
    if n - holes >= 3 and (sizes[-1] >= k + 2 or many):
        exact = (k + 5) * n + holes * (n - k - 1)
    return (Snapshot(range(k + 4 * n), edges), left, right), exact
