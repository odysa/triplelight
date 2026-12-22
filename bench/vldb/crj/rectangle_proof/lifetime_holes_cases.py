"""Independent compressed-word pricing and physical replay at selected scales."""
from bisect import bisect_left, bisect_right
from collections import Counter

from .lifetime_chains_checks import _need
from .lifetime_holes import Holes
from .lifetime_shared import Allocation


def _replay(d, holes, objects, runs):
    """Compute trigger and last-owner times by searching actual release coordinates."""
    offsets = [[] for _ in d.parts]
    rank = [0]*len(d.parts)
    end = 0
    for s, length in runs:
        _need(length > 0, "empty run")
        offsets[s].append((rank[s], end))
        rank[s] += length
        end += length
    _need(tuple(rank) == tuple(map(len, d.parts)), "incomplete word")

    def when(s, k):
        p = bisect_right(offsets[s], k, key=lambda t: t[0])-1
        local, physical = offsets[s][p]
        return physical+k-local

    def owner(v):
        for s, chain in enumerate(d.parts):
            k = bisect_left(chain, v)
            if k < len(chain) and chain[k] == v:
                return when(s, k)
        raise ArithmeticError("missing release")

    adds, drops = Counter(), Counter()
    for item in objects:
        tails = [(i, d.n-1-int((i, d.n-1) in holes)) for i in item.rows]
        tails += [(d.m-1-int((d.m-1, j) in holes), j) for j in item.cols]
        last = max(map(owner, tails))
        first = end
        for cell in item.triggers:
            start = end
            for s, chain in enumerate(d.parts):
                k = bisect_left(chain, True, key=lambda p: d.reaches(cell, p))
                if k < len(chain):
                    start = min(start, when(s, k))
            _need(start <= last, "purchase after owners")
            first = min(first, start)
        adds[first] += item.size
        drops[last] += item.size-item.keep
    price = peak = 0
    for position in sorted(adds.keys() | drops.keys()):
        price += adds[position]
        peak = max(peak, price)
        price -= drops[position]
    return peak


def _stream(d, holes, objects, runs):
    """Price first purchases and final refunds on the actual emitted cell stream."""
    purchases, refunds = {}, {}
    remaining = []
    for index, item in enumerate(objects):
        for cell in item.triggers:
            purchases.setdefault(cell, []).append(index)
        tail = {(i, d.n-1-int((i, d.n-1) in holes)) for i in item.rows}
        tail.update((d.m-1-int((d.m-1, j) in holes), j) for j in item.cols)
        remaining.append(len(tail))
        for cell in tail:
            refunds.setdefault(cell, []).append(index)
    cols, rows = [-1]*d.n, [-1]*d.m
    bought = set()
    price = peak = count = 0
    for i, j in d.expand(s for s, n in runs for _ in range(n)):
        _need(i > cols[j] and j > rows[i] and (i, j) not in holes, "wrong real order")
        cols[j], rows[i] = i, j
        for v in purchases.get((i, j), ()):
            if v not in bought:
                price += objects[v].size
                bought.add(v)
        peak = max(peak, price)
        for v in refunds.get((i, j), ()):
            remaining[v] -= 1
            if not remaining[v]:
                price -= objects[v].size-objects[v].keep
        count += 1
    _need(count == d.m*d.n-len(holes) and not any(remaining), "incomplete real order")
    return peak


def _fees(m, n, holes, row_set, col_set):
    for i in row_set:
        first = int((i, 0) in holes)
        yield Allocation(2192, 0, ((i, first),), (i,))
        j = (i+1) % n
        if (i, j) in holes:
            j = (j+1) % n
        yield Allocation(5440, 0, ((i, j),), (i,), (j,))
    for j in col_set:
        first = int((0, j) in holes)
        yield Allocation(2192, 0, ((first, j),), (), (j,))


def _run(m, n, holes, rows, cols, *, expand=True):
    d = Holes(m, n, holes)
    objects = tuple(_fees(m, n, holes, rows, cols))
    oracle = d.prices(objects)
    stats = Counter()
    price = oracle.exact()
    runs = oracle.runs(price, stats=stats)
    _need(not oracle.possible(price-1), "unsaturated lower bound")
    _need(_replay(d, holes, objects, runs) == price, "wrong compressed order cost")
    if expand:
        _need(_stream(d, holes, objects, runs) == price, "wrong physical cost")
    return dict(m=m, n=n, fees=len(objects), omissions=len(holes),
                extra=len(d.parts)-2, positions=oracle.m+oracle.n,
                terminals=sum(map(len, d.parts)), runs=len(runs),
                expanded=d.m*d.n-len(holes) if expand else 0, peak=price, **stats)


def cases():
    for n in (4, 8, 32):
        yield _run(n, n, {(i, i) for i in range(n)}, range(n), range(n))
    for m, n in ((127, 128), (128, 127), (512, 512)):
        yield _run(m, n, {(17, n-1), (m-1, 21)}, range(m), range(n))
    for m, n in ((2**10, 2**10+1), (2**40, 2**40+1)):
        holes = {(17, n-1), (m-1, 21), (36, 72), (37, 71)}
        rows = (0, 17, 36, 37, 71, m//2, m-2, m-1)
        cols = (1, 21, 71, 72, n//2, n-2, n-1)
        yield _run(m, n, holes, rows, cols, expand=m <= 1024)
