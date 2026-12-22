"""Exhaustive small actual partner histories independent of the release sweep."""
from collections import Counter
from itertools import accumulate, combinations, product
import json
from random import Random

from .lifetime_order_checks import _orders
from .lifetime_release import pairs
from .lifetime_shared import Allocation, Shared


def _indices(m, n, order):
    at = {cell: t for t, cell in enumerate(order)}
    if len(at) != m*n:
        raise ArithmeticError("incomplete schedule")
    rows = [at[i, n-1] for i in range(m)]
    cols = [at[m-1, j] for j in range(n)]
    cuts = tuple(sum(y < x for y in cols) for x in rows[:-1])
    return at, rows, cols, cuts


def _peak(plan, objects):
    at, rows, cols, _ = plan
    cost = [0]*(len(at)+1)
    for block in objects:
        first = min(at[t] for t in block.triggers)
        last = max([rows[i] for i in block.rows]+[cols[j] for j in block.cols])
        if last < max(at[t] for t in block.triggers):
            raise ArithmeticError("owner already gone")
        cost[first] += block.size
        cost[last+1] -= block.size-block.keep
    return max(accumulate(cost))


def _compare(m, n, objects, plans, stats):
    runs = [(_peak(plan, objects), plan[-1]) for plan in plans]
    oracle = Shared(m, n, objects)
    opt = min(price for price, _ in runs)
    if opt != oracle.exact():
        raise ArithmeticError(("optimum", m, n, objects))
    for cap in range(sum(a.size for a in objects)+1):
        word = oracle.word(cap)
        if cap < opt:
            if word is not None:
                raise ArithmeticError(("false success", word, cap, opt))
            continue
        expected = [cuts for price, cuts in runs if price <= cap]
        maxima = tuple(map(max, zip(*expected, strict=True)))
        if word is None:
            raise ArithmeticError(("missing witness", cap))
        witness = _indices(m, n, pairs(word))
        if witness[-1] != maxima or _peak(witness, objects) > cap:
            raise ArithmeticError(("bad witness", word, maxima, cap, objects))
        stats["witnesses"] += 1
    stats.update(profiles=1, schedules=len(plans), budgets=sum(a.size for a in objects)+1)


def _subsets(seq):
    return [s for k in range(len(seq)+1) for s in combinations(seq, k)]


def _full(m, n, stats):
    cells = list(product(range(m), range(n)))
    shapes = []
    for rows in _subsets(range(m)):
        for cols in _subsets(range(n)):
            covered = {(i, j) for i, j in cells if
                       any(i <= x for x in rows) or any(j <= y for y in cols)}
            for visits in _subsets(cells)[1:]:
                if covered.issuperset(visits):
                    shapes.append((visits, rows, cols))
                    continue
                try:
                    Shared(m, n, [Allocation(1, 0, visits, rows, cols)])
                except ValueError:
                    stats["unsafe_rejected"] += 1
                else:
                    raise ArithmeticError("unsafe retirement accepted")
    stats["valid_shapes"] += len(shapes)
    plans = [_indices(m, n, p) for p in _orders(m, n)]
    _compare(m, n, (), plans, stats)
    for x, y in product(shapes, repeat=2):
        _compare(m, n, (Allocation(1, 0, *x), Allocation(2, 1, *y)), plans, stats)


def _profile(m, n, rng):
    for _ in range(rng.randint(2, 6)):
        rows = tuple(i for i in range(m) if rng.randrange(3) == 0)
        cols = tuple(j for j in range(n) if rng.randrange(3) == 0)
        if not (rows or cols):
            rows = (rng.randrange(m),)
        candidates = [(i, j) for i in range(m) for j in range(n)
                      if i <= max(rows, default=-1) or j <= max(cols, default=-1)]
        size = rng.randint(1, 7)
        visits = rng.sample(candidates, rng.randint(1, min(5, len(candidates))))
        yield Allocation(size, rng.randint(0, size), tuple(visits), rows, cols)


def cases():
    full, sampled = Counter(), Counter()
    for m, n in product((1, 2), repeat=2):
        _full(m, n, full)
    rng = Random(843)
    for m, n in ((1, 7), (7, 1), (2, 4), (4, 2), (3, 3), (3, 4), (4, 3), (4, 4)):
        plans = [_indices(m, n, p) for p in _orders(m, n)]
        for _ in range(8 if m*n == 16 else 80):
            _compare(m, n, list(_profile(m, n, rng)), plans, sampled)
    return dict(exhaustive=full, random=sampled)


if __name__ == "__main__":
    print(json.dumps(cases(), indent=2))
