"""Adverse graph tails and abstract incidence streams for slot replacement."""
from collections import Counter

from .hot_join import Registry
from .walks import Snapshot


def bookends(n):
    """Only two small supports can fit before the many middle columns arrive."""
    if n < 6:
        raise ValueError("each hub needs at least two targets")
    left = {3+2*n+i: 1+i%5 for i in range(n)}
    right = {3+3*n+j: 1+j%7 for j in range(n)}
    edges = [(s, 3+i) for i, s in enumerate(left)]
    edges.extend((3+i, h) for h in range(3) for i in range(n))
    for j, t in enumerate(right):
        hub = 0 if j in (0, n-1) else 1 if j >= n-3 else 2
        edges.extend(((hub, 3+n+j), (3+n+j, t)))
    return Snapshot(range(3+4*n), edges), left, right


class _Unopened:
    """All incidence scans still run. No active role needs a tree update."""
    used = 0


def _counter(width, margin):
    service = Registry(width, Counter(), margin=margin)
    sizes = [[0, 0] for _ in range(width+1)]

    def add(v, side):
        sizes[v][side] += 1
        service.add(side, v + sizes[v][side]*(width+1), v)
        service.install((_Unopened, _Unopened))

    for v in range(width+1):
        for side in (0, 1, 0, 1):
            add(v, side)
    return service, sizes, add


def rising(width, per_label, *, margin):
    service, sizes, add = _counter(width, margin)
    for _ in range((width+1)*2*(per_label-2)):
        v = next(i for i in range(width+1) if i not in service.labels)
        add(v, int(sizes[v][0] > sizes[v][1]))
    service.report()
    result = service.stats
    if (result["interior"] < result["area"] - result["incidences"]
            or result["interior"] > (width+1)*result["residual"] + margin*result["incidences"]
            or margin and result["slot_scans"] > 6*result["incidences"] + 2*result["interior"]):
        raise ArithmeticError("rising squares")
    return dict(width=width, mean_size=per_label, margin=margin, sizes=sizes, **result)


def alternating(turns, *, margin):
    service, sizes, add = _counter(1, margin)
    for i in range(turns):
        for _ in range(1 if i == 0 else 2):
            add(1-i%2, 0)
    service.report()
    result = service.stats
    if (result["replacements"] != (0 if margin else turns)
            or result["residual"] != turns or result["incidences"] != 2*turns+7
            or result["slot_scans"] != (4 if margin else 4+turns*(turns+8))):
        raise ArithmeticError("switch count")
    return dict(turns=turns, margin=margin, sizes=sizes, **result)
