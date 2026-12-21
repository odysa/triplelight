"""Two interleaved parent classes with opposite canonical owners."""
from itertools import chain

from .walks import Snapshot


def _ids(n):
    if n < 24:
        raise ValueError("at least 24 terms per shore")
    blocks = [range(6, 6+5*n)]
    for size in (3*n, n, n, n, n):
        start = blocks[-1].stop
        blocks.append(range(start, start+size))
    return blocks


def _children(i, n):
    if i == 0:
        return 0, 5
    if i == 1 or i >= (2*n+2)//3:
        return 1, 2, 3, 4
    return 1, 2, 5


def _parents(j):
    return ((4, 5), (0, 2), (3, 5), (0, 1))[j%4]


def crossed(n):
    incoming, outgoing, x, y, rows, columns = _ids(n)
    edges = list(zip(rows, x))+list(zip(y, columns))
    edges.extend((v, h) for i, v in enumerate(x) for h in _children(i, n))
    edges.extend((h, v) for j, v in enumerate(y) for h in _parents(j))
    edges.extend((v, 4) for v in incoming)
    edges.extend((h, v) for v in outgoing for h in (0, 1))
    return Snapshot(range(columns.stop), edges), dict.fromkeys(rows, 1), dict.fromkeys(columns, 1)


def expected(n):
    incoming, outgoing, x, y, rows, columns = _ids(n)
    for i in range(n):
        yield 0, rows[i], x[i], False
        yield 1, columns[i], y[i], False
    rev = chain([None, 4, 5, None], incoming)
    fwd, odd = (chain([None], outgoing) for _ in range(2))
    for i in range(n):
        for v in (None, *_children(i, n)):
            yield 0, rows[i], v, False
            yield 1, columns[0], next(rev), False
        if i:
            for pos, u in enumerate((None, *_parents(i))):
                origin = int(i%2 == 1 and pos == 2)
                yield 0, rows[origin], next(odd if origin else fwd), False
                yield 1, columns[i], u, False


def prices(n):
    p = n-(2*n+2)//3+1
    return 16*n-8+2*p, 9*n-1+p


def wire(word):
    """One reverse arc with a prescribed per-strip subset of the two owner labels."""
    if any(c not in "0hdb" for c in word):
        raise ValueError("expected empty, H, D or both")
    n = len(word)+2
    padding = range(3, 3+12*n)
    x = range(padding.stop, padding.stop+n)
    spare = range(x.stop, x.stop+n)
    y = range(spare.stop, spare.stop+2)
    s = range(y.stop, y.stop+n)
    t = range(s.stop, s.stop+2)
    edges = list(zip(s, x))+list(zip(y, t))
    edges.extend(((0, y[1]), (1, 2), (1, y[0]), (1, y[1])))
    edges.extend((v, 1) for v in padding)
    for i, symbol in enumerate("db"+word):
        for label, one in enumerate("hd"):
            edges.append((x[i] if symbol in (one, "b") else spare[i], label))
    return Snapshot(range(t.stop), edges), dict.fromkeys(s, 1), dict.fromkeys(t, 1)


def wire_prices(word):
    depths = sum({"0": 3, "h": 9, "d": 3, "b": 4}[c] for c in word)
    positives = 4+sum({"0": 0, "h": 1, "d": 2, "b": 2}[c] for c in word)
    return 20+2*depths, 14+depths, positives
