"""Suspend the gate in either half of an ordinary or a sparse paid round."""
from random import Random

from .guarded_bridge_cases import pulse, _lanes
from .guarded_cases import _bag
from .guarded_graph import fixture
from .guarded_window_cases import _proof


def chain(n, odd):
    """One late negative in a row whose other targets share a positive witness."""
    x, y, s, t = [range(2+j*n, 2+(j+1)*n) for j in range(4)]
    if odd:
        t, y = t[1:], y[1:]
    need = n//2
    arcs = [*zip(s, x), *zip(y[:-1], t[:-1])]
    arcs.extend((v, 1) for v in x)
    arcs.extend((1, v) for v in y[:-1])
    arcs.extend((v, t[-1]) for i, v in enumerate(s) if i != need)
    left = [s[need], *range(4*n+2, 24*n+2)]
    right = [t[-1], *range(24*n+2, 44*n+2)]
    arcs.extend(zip(left, left[1:]))
    arcs.extend(zip(right[1:], right))
    return fixture(arcs, _bag(s), _bag(t))


def native():
    for n in (32, 64, 128):
        for odd in (False, True):
            yield f"chain-{n}-{n-int(odd)}", chain(n, odd), _proof()
    for n in (127, 224):
        for odd in (False, True):
            yield f"pulse-{n}-{n-int(odd)}", pulse(n, odd), _proof()


def random_cases():
    rng = Random(1303)
    for _ in range(64):
        n = rng.randrange(30, 64)
        alias = rng.choice(("source", "target", None))
        h = rng.randrange(1, 4)
        def roles(i):
            return [v for v in range(h) if rng.randrange(6)]
        data = _lanes(n, roles, roles, h, alias=alias)
        yield data, dict(star=bool(alias), projection=rng.choice(("Marks", "Cells", "Raw")),
                         meeting=True)
