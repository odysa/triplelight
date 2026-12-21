"""Adversarial intersections and owner uncertainty under the paired event model."""
from itertools import chain

from .walks import Snapshot


def _terms(n, d):
    if n < 3 or d < 1:
        raise ValueError("expected three rows and a nonempty witness set")
    terms = [range(d)]
    padding = 8+(n-1)*(2*d+5)
    for size in (1, padding, padding, n, n, n, n):
        start = terms[-1].stop
        terms.append(range(start, start+size))
    return terms


def overlap(n, d):
    hubs, z, incoming, outgoing, x, y, rows, cols = _terms(n, d)
    edges = list(zip(rows, x))+list(zip(y, cols))
    edges.extend(((x[0], hubs[-1]), (z[0], y[0])))
    edges.extend((v, z[0]) for v in x)
    edges.extend((u, h) for u in x[1:] for h in hubs)
    edges.extend((h, v) for v in y[1:] for h in hubs)
    edges.extend((hubs[-1], v) for v in outgoing)
    edges.extend((v, z[0]) for v in incoming)
    return Snapshot(range(cols.stop), edges), dict.fromkeys(rows, 1), dict.fromkeys(cols, 1)


def chronology(n, d):
    hubs, z, incoming, outgoing, x, y, rows, cols = _terms(n, d)
    fwd = chain([None], outgoing)
    rev = iter(incoming)
    for f, r in zip((x[0], None, hubs[-1], z[0]), (y[0], None, z[0], None)):
        yield 0, rows[0], f, False
        yield 1, cols[0], r, False
    for j in range(1, n):
        for r in (y[j], None, *hubs):
            yield 0, rows[0], next(fwd), False
            yield 1, cols[j], r, False
    for i in range(1, n):
        for f in (x[i], None, *hubs, z[0]):
            yield 0, rows[i], f, False
            yield 1, cols[0], next(rev), False


def overlap_prices(n, d):
    event_opt = 7+(n-1)*(2*d+5)
    scans = n+(d-1)*(n-1)**2
    return dict(events=2*(event_opt-3), event_opt=event_opt, calls=2*n-1,
                extra=(d-1)*(n-1)**2, owner_opt=scans, memo=n+(d-1)*(n-1))


def uncertain(d, choice):
    if d < 2 or choice not in range(d):
        raise ValueError("invalid hidden label")
    filler = range(d-1)
    w = d-1
    labels = range(d, 2*d)
    start = 2*d
    rows = range(start, start+3)
    spare, target = rows.stop, rows.stop+1
    edges = [(rows[0], v) for v in filler]
    edges.extend(((rows[0], labels[-1]), (rows[1], labels[1]), (w, labels[0])))
    for j, v in enumerate(labels):
        edges.extend(((v, target), (rows[2] if j == choice else spare, v)))
    return Snapshot(range(target+1), edges), dict.fromkeys(rows, 1), {target: 1}
