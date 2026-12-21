"""Shared labels, late optima, complement failures and interleaved aliases."""
from .guarded_cases import bridge
from .guarded_graph import fixture


def _bag(labels):
    return [(v, i % 7+1) for i, v in enumerate(labels)]


def _lanes(n, rows, columns, width, *, alias=None):
    x, y, s, t = [list(range(width+j*n+1, width+(j+1)*n+1)) for j in range(4)]
    edges = [*zip(s, x)]
    for i in range(n):
        edges.extend((x[i], h+1) for h in rows(i))
        edges.extend((h+1, y[i]) for h in columns(i))
    if alias is None:
        return fixture([*edges, *zip(y, t)], _bag(s), _bag(t))
    edges.extend([*zip(t, x), *zip(y, s), *zip(y, t)])
    return fixture(edges, _bag([*s, *t]), _bag(s if alias == "source" else [*s, *t]))


def pulse(n, odd):
    """Long disconnected rows repeatedly raise the observed event cost."""
    x, y, s, t = [list(range(2+j*n, 2+(j+1)*n)) for j in range(4)]
    if odd:
        t.pop()
    arcs = [*zip(y, t), *((1, j) for j in y)]
    start = 4*n+2
    interruptions = {32: 4, 80: 12, 180: 36}
    for i, root in enumerate(s):
        if i in interruptions:
            stop = start+n*interruptions[i]
            arcs.append((root, start))
            arcs.extend((v, v+1) for v in range(start, stop))
            start = stop+1
        else:
            arcs.extend(((root, x[i]), (x[i], 1)))
    return fixture(arcs, _bag(s), _bag(t))


def grid(n):
    """One term per joint role cell, so diagonal work exceeds both factors."""
    labels = range(1, n*n+1)
    v, h = n*n+1, n*n+2*n+1
    edges = [(a, v+(a-1)//n) for a in labels]
    edges.extend((v+n+(a-1) % n, a) for a in labels)
    edges.extend((v+i, h) for i in range(n))
    edges.extend((h, v+n+i) for i in range(n))
    return fixture(edges, _bag(labels), _bag(labels))


def dense_head(n):
    """The first disconnected pair exhausts two distinct loop-free cliques."""
    h = 2*n+1
    arcs = [(u, v) for start in (1, n+1)
            for u in range(start, start+n) for v in range(start, start+n) if u != v]
    s, x, y, t = [range(h+i*n+1, h+(i+1)*n) for i in range(4)]
    arcs.extend(zip(s, x))
    arcs.extend((v, h) for v in x)
    arcs.extend((h, v) for v in y)
    arcs.extend(zip(y, t))
    return fixture(arcs, _bag([1, *s]), _bag([n+1, *t]))


def series(n):
    for count in range(4):
        yield f"gap{count}", False, bridge(n, count)
    for width in (2, 5):
        yield f"rotating{width}", False, _lanes(
            n, lambda i: [i % width], lambda j: range(width), width)
    split = lambda i: [i % 2]
    yield "split", False, _lanes(n, split, split, 2)
    for k in (1, 2):
        isolate = lambda i: [min(i, k)]
        yield f"decoy{k}", False, _lanes(n, isolate, isolate, k+1)
    yield "twist", False, _lanes(n, lambda i: (0, 1),
                                  lambda j: [h for h in range(2) if h != j], 2)
    for alias in ("source", "target"):
        yield alias, True, _lanes(n, lambda i: [0], lambda j: [0], 1, alias=alias)


def native():
    from .guarded_checks import jobs

    for name, _, data in series(8):
        yield name, data, jobs()
    for n in (127, 384):
        for name, star, data in series(n):
            yield f"{name}-{n}", data, [dict(star=star, projection="Marks", meeting=True)]
    for n in (127, 224):
        for odd in (False, True):
            yield f"pulse-{n}-{n-int(odd)}", pulse(n, odd), [
                dict(star=False, projection="Marks", meeting=True)]
    for n in (8, 32):
        yield f"grid-{n}", grid(n), [dict(star=True, projection="Marks", meeting=True)]
    for n in (32, 96, 192):
        yield f"dense-{n}", dense_head(n), [dict(star=False, projection="Marks", meeting=True)]
