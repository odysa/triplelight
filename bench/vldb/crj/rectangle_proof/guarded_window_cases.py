"""Deterministic support drift, active gaps, aliases and migration controls."""
from .guarded_bridge_cases import _lanes, grid
from .guarded_cases import _bag, bridge
from .guarded_checks import jobs
from .guarded_graph import fixture


def heavy(q):
    """The first reverse tape holds q+1 labels. All other targets retire."""
    d, a, u, w, p = [range(k*q+1, (k+1)*q+1) for k in range(5)]
    s = 5*q+1
    t = range(s+1, s+q+1)
    edges = [(s, v) for v in d]
    edges.append((s, t[0]))
    edges.extend((v, t[0]) for v in u)
    edges.extend(zip(d, a))
    edges.extend(zip(w, u))
    edges.extend(zip(p, t[1:]))
    return fixture(edges, [(s, 1)], [(v, 1) for v in t])


def carry(q):
    """A long miss in the middle keeps later reverse roles unopened."""
    g = q//2
    s, t, x, y = [range(2+k*q, 2+(k+1)*q) for k in range(4)]
    edges = [*zip(s, x), *zip(y, t)]
    edges.extend((i, 1) for i in x)
    edges.extend((1, j) for j in y[:g])
    path = [y[g], *range(4*q+2, 10*q+2)]
    edges.extend(zip(path[1:], path))
    return fixture(edges, _bag(s), _bag(t))


def _proof(star=False):
    return [dict(star=star, projection="Marks", meeting=True)]


def native():
    for name, data in (("small-chain", carry(8)), ("small-heavy", heavy(8)),
                       ("small-hole", bridge(8, 5))):
        yield name, data, jobs()
    for q in (32, 128, 512, 2048):
        yield f"heavy-{q}", heavy(q), _proof()
    for q in (16, 32, 64, 128):
        yield f"carry-{q}", carry(q), _proof()
    for n in (127, 384):
        for g in (0, 7, n//4, n//2, n//2+1, 3*n//4, n-2, n):
            yield f"omit-{n}-{g}", bridge(n, g), _proof()
        for width in (2, 3):
            lane = lambda i: [i % width]
            yield f"lane-{n}-{width}", _lanes(n, lane, lane, width), _proof()
    for n in (18, 32):
        yield f"grid-{n}", grid(n), _proof(True)
    for n in (32, 127):
        for alias in ("source", "target"):
            yield f"alias-{alias}-{n}", _lanes(n, lambda i: [0],
                lambda j: [] if j % 4 == 0 else [0], 1, alias=alias), _proof(True)
