"""Ordered versus striped support at identical optimal traversal price."""
from .walks import Snapshot


def padded(n, k, *, striped=False):
    if not 1 <= k <= n//3:
        raise ValueError("expected at least three targets per hub")
    # The first hub's output and last hub's input delay different directed tapes.
    incoming = range(k, k+(k+1)*n)
    outgoing = range(incoming.stop, incoming.stop+2*n)
    x = range(outgoing.stop, outgoing.stop+n)
    y = range(x.stop, x.stop+n)
    rows = range(y.stop, y.stop+n)
    cols = range(rows.stop, rows.stop+n)
    edges = list(zip(rows, x)) + list(zip(y, cols))
    edges.extend((u, h) for u in x for h in range(k))
    edges.extend((k-1-(j % k if striped else j*k//n), z) for j, z in enumerate(y))
    edges.extend((u, k-1) for u in incoming)
    edges.extend((0, v) for v in outgoing)
    return Snapshot(range(cols.stop), edges), dict.fromkeys(rows, 1), dict.fromkeys(cols, 1)


def prices(n, k):
    return 2*(k+4)*n-4, (k+5)*n


def calls(n, k, striped):
    if not 3 <= k <= n//3:
        raise ValueError("count formula requires at least three hubs")
    a, common = n//k, 3*n-2
    extra = a+a*n-k*a*(a+1)//2 if striped else 2*a-1
    return dict(common=common, point=common+a*(n-2), jump=common+extra, releases=extra)
