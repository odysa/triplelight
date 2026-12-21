"""A decoy common label on one striped target."""
from itertools import chain

from .walks import Snapshot


def _ids(n, k, *, output=2):
    if not 3 <= k <= n//3:
        raise ValueError("expected at least three groups and three targets each")
    incoming = range(k+1, k+1+(k+1)*n)
    outgoing = range(incoming.stop, incoming.stop+output*n)
    x = range(outgoing.stop, outgoing.stop+n)
    y = range(x.stop, x.stop+n)
    rows = range(y.stop, y.stop+n)
    cols = range(rows.stop, rows.stop+n)
    return incoming, outgoing, x, y, rows, cols


def decoy(n, k, *, misplaced=False):
    incoming, outgoing, x, y, rows, cols = _ids(n, k)
    edges = list(zip(rows, x)) + list(zip(y, cols))
    edges.extend((u, h) for u in x for h in range(1, k+1))
    edges.extend((k-j%k, z) for j, z in enumerate(y))
    edges.extend((u, k) for u in incoming)
    edges.extend((int(misplaced), v) for v in outgoing)
    edges.extend(((x[0], 0), (0, y[2*k-1])))
    return Snapshot(range(cols.stop), edges), dict.fromkeys(rows, 1), dict.fromkeys(cols, 1)


def expected(n, k):
    incoming, outgoing, x, y, s, t = _ids(n, k)
    for i in range(n):
        yield 0, s[i], x[i], False
        yield 1, t[i], y[i], False
    rev = chain([None, k, None], incoming)
    fwd = chain([None], outgoing)
    for i in range(n):
        for v in (None, *range(int(i > 0), k+1)):
            yield 0, s[i], v, False
            yield 1, t[0], next(rev), False
        if i:
            for u in (None, 0 if i == 2*k-1 else k-i%k):
                yield 0, s[0], next(fwd), False
                yield 1, t[i], u, False
            if i == 2*k-1:
                yield 0, s[1], None, False
                yield 1, t[i], 1, False


def prices(n, k):
    a = n//k
    base = 3*n-2+a
    scan = base+1+a*n-k*a*(a+1)//2
    return dict(events=2*(k+4)*n, optimum=(k+5)*n+2, scan=scan,
                empty=scan-k, guard=base+n-2*k+int(k>3))


def _teams(n, k, first):
    if n < max(12, 3*k):
        raise ValueError("undersized owner separation")
    boundary = (2*n+2)//3
    if first:
        return range(k), k, {1, *range(boundary, n)}
    return range(1, k+1), 0, set(range(n))-{1}


def rivals(n, k, *, first):
    incoming, outgoing, x, y, rows, cols = _ids(n, k, output=3)
    hubs, extra, cohort = _teams(n, k, first)
    edges = list(zip(rows, x))+list(zip(y, cols))
    for i, u in enumerate(x):
        edges.extend((u, h) for h in (hubs if i in cohort else (extra,)))
    for j, v in enumerate(y):
        edges.extend(((extra, v), (hubs[k-1-j%k], v)))
    edges.extend((u, min(hubs[-1], extra))
                 for u in incoming)
    edges.extend((extra if first else hubs[0], v) for v in outgoing)
    return Snapshot(range(cols.stop), edges), dict.fromkeys(rows, 1), dict.fromkeys(cols, 1)


def rivals_expected(n, k, first):
    incoming, outgoing, x, y, s, t = _ids(n, k, output=3)
    hubs, extra, cohort = _teams(n, k, first)
    for i in range(n):
        yield 0, s[i], x[i], False
        yield 1, t[i], y[i], False
    rev = chain([None, *sorted((hubs[-1], extra)), None], incoming)
    fwd = iter(outgoing) if first else chain([None], outgoing)
    for i in range(n):
        step = (None, *hubs) if i in cohort else (None, extra)
        if i == 0 and first:
            step += (None,)
        for v in step:
            yield 0, s[i], v, False
            yield 1, t[0], next(rev), False
        if i:
            for u in (None, *sorted((hubs[k-1-i%k], extra))):
                yield 0, s[0], next(fwd), False
                yield 1, t[i], u, False


def rivals_prices(n, k, first):
    p = len(_teams(n, k, first)[2])
    return 12*n+2*p*(k-1)-(4 if first else 6), 7*n+p*(k-1)
