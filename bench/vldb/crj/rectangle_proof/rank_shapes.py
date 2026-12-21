"""Positive products with tunable witness overlap, ordering and dilution."""
from .walks import Snapshot


NAMES = ("split", "interleaved", "dilute", "trap", "alternating", "skew")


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


def laggard(n, k=32):
    """Balanced owner supports. After two rows only the last owner is useful."""
    if n < 5 or not 2 <= k <= n // 2 or n % k:
        raise ValueError("need equal groups of at least two positions")
    x = k + 8 * n
    a = x + 1
    left = [(x + 2 + n + i, 1) for i in range(n)]
    right = [(x + 2 + 2 * n + i, 1) for i in range(n)]
    edges = [(s, a if i else x) for i, (s, _) in enumerate(left)]
    edges.extend((v, h) for v in range(k, x + 1) for h in range(k))
    edges.append((a, k - 1))
    for j, (t, _) in enumerate(right):
        y, h = x + 2 + j, j * k // n
        edges.extend(((h, y), (y, t)))
        if h < k - 1:
            edges.append((a, y))
    end = x + 2 + 3 * n
    edges.extend((x, z) for z in range(end, end + 2 * n))
    return (Snapshot(range(end + 2 * n), edges), left, right), 7 * n - n // k + k - 1


def late_root(n, k=32):
    """A last row proven at an actual root, never at its first label."""
    if n < 7 or not 3 <= k <= n // 2 or n % k:
        raise ValueError("need at least seven rows and nonempty equal groups")
    x = k + 10 * n
    a = x + n + 1
    left = [(x + 1 + i, 1) for i in range(n)]
    right = [(a + 1 + 3 * n + i, 1) for i in range(n)]
    final = left[-1][0]
    edges = [(s, a if i else x) for i, (s, _) in enumerate(left[:-1])]
    edges.extend((v, h) for v in range(k, x + 1) for h in range(k))
    edges.extend(((a, k - 1), (final, k - 1)))
    edges.extend((a, z) for z in range(a + 1, a + 1 + 2 * n))
    for j, (t, _) in enumerate(right):
        y, h = a + 1 + 2 * n + j, j * k // n
        edges.extend(((h, y), (y, t)))
        if h < k - 1:
            edges.extend(((final, y), (a, y)))
    end = a + 1 + 4 * n
    edges.extend((x, z) for z in range(end, end + 2 * n))
    return (Snapshot(range(end + 2 * n), edges), left, right), 8 * n - 2 * (n // k) + k - 3


def turnover(n, k=32):
    """Half the roster expires, demoting a useful final owner."""
    if n < 12 or k < 3 or n % (2 * k):
        raise ValueError("need a balanced first half and a nonempty second half")
    x = k + 10 * n + 1
    a, base = x + 1, x + 2
    left = [(base + n + i, 1) for i in range(n)]
    right = [(base + 2 * n + i, 1) for i in range(n)]
    edges = [(s, a if i else x) for i, (s, _) in enumerate(left[:-1])]
    edges.extend(((left[-1][0], 0), (0, a), (k, a), (a, k)))
    edges.extend((v, h) for v in range(k + 1, x + 1) for h in range(1, k + 1))
    for j, (t, _) in enumerate(right):
        if j >= n // 2:
            edges.append((a, t))
        else:
            y, h = base + j, 1 + 2 * j * k // n
            edges.extend(((h, y), (y, t)))
            if h < k:
                edges.append((a, y))
    end = base + 3 * n
    edges.extend((x, z) for z in range(end, end + 5 * n))
    return (Snapshot(range(end + 5 * n), edges), left, right), 7 * n + k + 1 - n // (2 * k)


def surplus(n, k, extra=32, *, front=False, mixed=False):
    """A complete positive rectangle with permanently local, unassigned columns."""
    if k < 2 or not 1 <= extra <= n - k:
        raise ValueError("need one local column and one transit column per hub")
    if mixed and (not front or n < 2 * extra):
        raise ValueError("need the local columns first and enough rows per label")
    a = k + 2 * n
    bases = [a, a + 1] if mixed else [a]
    offset = a + len(bases)
    left = [(offset + n + i, 1) for i in range(n)]
    right = [(offset + 2 * n + i, 1) for i in range(n)]
    edges = [(s, bases[-1 - i % len(bases)]) for i, (s, _) in enumerate(left)]
    edges.extend((x, h) for x in range(k, offset) for h in range(k))
    for j, (t, _) in enumerate(right):
        rank = j - extra if front else j
        if 0 <= rank < n - extra:
            y = offset + j
            edges.extend(((rank % k, y), (y, t)))
        else:
            edges.extend((v, t) for v in bases)
    end = offset + 3 * n
    if mixed:
        edges.extend((a + 1, z) for z in range(end, end + 3 * n))
        end += 3 * n
    exact = (k + 5) * n - (3 - len(bases)) * extra
    return (Snapshot(range(end), edges), left, right), exact


def hubs(n, k, *, name="split", holes=0):
    if name not in NAMES or not 1 <= k <= n:
        raise ValueError("invalid hub family")
    if name in ("trap", "alternating") and k < 3:
        raise ValueError("traps require at least three hubs")
    if name == "skew" and k < 2:
        raise ValueError("skew requires two final hubs")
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
        elif name == "skew":
            g = i if i < k - 2 else k - 2 + i % 2
        else:
            g = i * k // n
        edges.append((g, y))
        sizes[g] += 1
    exact = None
    many = omitted is None and k >= 2 and min(sizes) >= 2
    skew = name == "skew" and sizes[-1] >= 3 and all(sizes)
    if n - holes >= 3 and (sizes[-1] >= k + 2 or many or skew):
        exact = (k + 5) * n + holes * (n - k - 1)
    return (Snapshot(range(k + 4 * n), edges), left, right), exact
