"""One-predicate selected alias, rank pressure and zero-payment examples."""
from .guarded_graph import fixture


def _bag(values):
    return [(v, 1+i % 5) for i, v in enumerate(values)]


def tiny():
    x, y = _bag(range(1, 4)), _bag(range(1, 5))
    bad = [(1, 3), (1, 4), (2, 3), (2, 4), (2, 5)]
    yield "guard", fixture([*bad, (4, 6)], _bag([2]), _bag([5, 4]))
    yield "alias-end", fixture(bad, _bag([2]), _bag([5, 4]))
    yield "identity", fixture([(1, 3), (2, 3)], _bag([2]), _bag([2, 1]))
    yield "promoted", fixture([(1, 2), (2, 2)], [(2, 3), (1, 2), (1, 5)], [(2, 2)])
    yield "prepay", fixture([(1, 3), (2, 1), (2, 2)], x, x)
    yield "middle", fixture([(1, 1), (1, 3), (2, 1), (2, 2), (2, 3)], x, x)
    yield "later", fixture([(2, 2), (2, 3), (3, 1), (3, 4)], y, y)
    yield "no-pay", fixture([(1, 2), (2, 1), (2, 3), (3, 1), (3, 3)], x, x)
    yield "clock", fixture([(5, 1), (5, 3), (5, 4), (9, 4)], _bag([5]), _bag([3]))
    yield "cycle", fixture([(1, 2), (2, 3), (3, 1), (6, 6), (7, 9)],
                           [(1, 4), (6, 2), (1, 3), (7, 0)], _bag([1, 9, 6]))
    yield "closed", fixture([(v, v) for v in range(1, 10)],
                            [(7, 2), (1, 0), (8, 1), (9, 2)], _bag(range(1, 7)))


def pressure(n, reverse=False, keep=False, holes=0):
    """All selected aliases are sorted. Inverse association maximizes heap rises."""
    z, s = n+1, 3*n+2
    targets = [z]+list(range(z+1, z+1+n))
    edges = [(s, z)]
    for i in range(n):
        x, u, v = 2*n+2+i, 1+i, 2*n+1-i
        edges.extend(((x, z), (x, u), (x, v), (s, u), (s, v)))
    if keep:
        edges.append((z, s+1))
    for j in range(abs(holes)):
        target = s+2+2*j
        edges.append((target+1, target))
        targets.insert(0 if holes < 0 else len(targets), target)
    if reverse:
        return fixture(((v, u) for u, v in edges), _bag(targets), _bag([s]))
    return fixture(edges, _bag([s]), _bag(targets))


def bridge(n, holes=0):
    """Both axes need n distinct roles, interior vertices can have aliases."""
    s, t, x, y = (range(2+k*n, 2+(k+1)*n) for k in range(4))
    edges = [*zip(s, x), *zip(y, t)]
    edges.extend((i, 1) for i in x)
    edges.extend((1, j) for j in y[holes:])
    return fixture(edges, _bag(s), _bag(t))


def profiles(n):
    return {"threshold": pressure(n), "reverse": pressure(n, True),
            "live": pressure(n, keep=True), "live-reverse": pressure(n, True, True),
            "prior": pressure(n, keep=True, holes=-1),
            "one": pressure(n, keep=True, holes=1),
            "two": pressure(n, keep=True, holes=2),
            "bridge": bridge(n), "negative": bridge(n, n),
            "one-miss": bridge(n, 1)}
