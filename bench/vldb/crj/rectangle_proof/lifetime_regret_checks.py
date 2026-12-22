"""Brute registry of split choices and orders for the sparse regret solver."""
from collections import Counter
from fractions import Fraction
from itertools import combinations, product
import json
from random import Random

from .lifetime_regret import Regret
from .lifetime_shared import Allocation
from .lifetime_unit_ratio import solve


def _words(m, n):
    for rows in combinations(range(m+n), m):
        yield "".join("r" if i in rows else "c" for i in range(m+n))


def _trials(word, cells, known):
    i = j = 0
    resident = 0
    bought = set()
    closed = set()
    levels = []
    for move in word:
        row = i+int(move == "r")
        col = j+int(move == "c")
        for k, item in enumerate(known):
            if k not in bought and any(x < row or y < col for x, y in item.triggers):
                resident += item.size
                bought.add(k)
        trial, opened = resident, 0
        for k, (x, y, weight) in enumerate(cells):
            if x < i and y < j:
                continue
            if x < row or y < col:
                trial += weight
                if x >= i and y >= j:
                    opened |= 1 << k
        levels.append((trial, opened))
        for k, item in enumerate(known):
            if k not in closed and all(r < row for r in item.rows) and all(c < col for c in item.cols):
                resident -= item.size-item.keep
                closed.add(k)
        i, j = row, col
    return levels


def _table(m, n, cells, known):
    amounts = [0]
    for _, _, weight in cells:
        amounts.extend([old+weight for old in amounts])
    table = {}
    for word in _words(m, n):
        trials = _trials(word, cells, known)
        table[word] = [max(q+amounts[x & mask] for q, x in trials) for mask in range(len(amounts))]
    return table, list(map(min, zip(*table.values(), strict=True)))


def _compare(m, n, cells, known, result):
    table, opt = _table(m, n, cells, known)
    solver = Regret(m, n, cells, known)
    if solver.base != opt[0]:
        raise ArithmeticError("baseline")
    best = min(max(x-y for x, y in zip(row, opt, strict=True)) for row in table.values())
    gap, plan = solver.optimal()
    if gap != best or solver.score(plan)[0] != best:
        raise ArithmeticError(("optimality", cells, known, m, n, best, gap, plan))
    for word, prices in table.items():
        worst = max(x-y for x, y in zip(prices, opt, strict=True))
        value, fail = solver.score(word)
        mask = sum(1 << i for i in fail)
        if value != worst or prices[mask]-opt[mask] != worst:
            raise ArithmeticError(("exposure", cells, word, worst, value))
    result.update(profiles=1, words=len(table), histories=len(table)*len(opt),
                  uncertain=len(cells), tariffs=2*len(cells), refreshed=solver.resolved,
                  positive=int(gap > 0), asymmetric=sum(a != b for a, b in
                      zip(solver.open_row, solver.open_col, strict=True)))


def _small():
    total = Counter()
    for m, n in ((1, 1), (1, 3), (3, 1), (2, 2), (2, 3), (3, 2)):
        for weights in product((0, 1, 2), repeat=m*n):
            cells = [(*divmod(k, n), x) for k, x in enumerate(weights) if x]
            _compare(m, n, cells, (), total)
    return total


def _random():
    rng = Random(1412)
    total = Counter()
    for m, n in ((3, 3), (3, 4), (4, 3), (4, 4)):
        places = list(product(range(m), range(n)))
        for _ in range(48):
            sites = sorted(rng.sample(places, rng.randint(1, 8)))
            cells = [(i, j, rng.randint(1, 19)) for i, j in sites]
            background = []
            for _ in range(rng.randint(1, 6)):
                size = rng.randint(1, 23)
                sample = rng.sample(places, rng.randint(1, 3))
                rows, cols = [], []
                for i, j in sample:
                    if rng.randrange(2):
                        rows.append(i)
                    else:
                        cols.append(j)
                background.append(Allocation(size, rng.randint(0, size), tuple(sample),
                                              tuple(set(rows)), tuple(set(cols))))
            _compare(m, n, cells, background, total)
    return total


def _gates(weights, target):
    # Force a choice between finishing the first row and revealing the large ticket.
    loads = (*weights, 3*target)
    width = sum(loads)
    n = len(loads)+1
    cells = [(0, j, fee) for j, fee in enumerate(loads, 1)]+[(1, 0, width)]
    known = (Allocation(4*width, 0, ((0, 0),), (0,)),
             Allocation(width+target, 0, ((0, 0),), (), (0,)),
             Allocation(4*width+target, 0, ((1, 1),), (), (1,)))
    table, opt = _table(2, n, cells, known)
    base = 6*width+target
    for word, prices in table.items():
        for split, price in enumerate(prices):
            extra = sum(w for j, w in enumerate(loads) if split >> j & 1)
            visible = width if split >> len(loads) else 0
            row = base+extra
            col = base+max(visible, extra-target)
            if min(row, col) != opt[split]:
                raise ArithmeticError("two-row optimum")
            if word.startswith("r"):
                if price < row or word.startswith("rc") and price != row:
                    raise ArithmeticError("row gate")
            elif word.startswith("cr"):
                if price != col:
                    raise ArithmeticError("column gate")
            elif price < 8*width+target:
                raise ArithmeticError("other prefix")
    return len(table)*len(opt)


def _strip(n):
    # The upper-left known charge leaves every other pair more than one fee of slack.
    known = (Allocation(n, 0, ((0, 0),), (0,), (0,)),)
    cells = [(i, i, 1) for i in range(1, n)]
    model = Regret(n, n, cells, known)
    gap, plan = model.optimal()
    if gap or model.resolved or model.score(plan)[0]:
        raise ArithmeticError("known slack")
    return dict(n=n, priced=len(cells), cells=n*n, resolved=model.resolved, optimum=model.base)


def _ratios():
    stats = Counter()

    def compare(m, n, sites, unit, known):
        fee, word, counts = solve(m, n, sites, unit=unit, known=known)
        table, opt = _table(m, n, [(*cell, unit) for cell in sites], known)
        relative = {order: max(Fraction(x, y) for x, y in zip(prices, opt, strict=True))
                    for order, prices in table.items()}
        if min(relative.values()) != fee or relative[word] != fee:
            raise ArithmeticError(("ratio", m, n, sites, unit, known, fee))
        stats.update(counts)
        stats.update(profiles=1, words=len(table), histories=len(table)*len(opt))

    for m, n in product(range(1, 4), repeat=2):
        cells = list(product(range(m), range(n)))
        for size in range(1, m*n+1):
            for sites in combinations(cells, size):
                compare(m, n, sites, 1, ())
    rng = Random(908)
    cells = list(product(range(4), repeat=2))
    for _ in range(64):
        sites = rng.sample(cells, rng.randint(1, 8))
        known = (Allocation(rng.randint(2, 9), 1, ((0, 0),), (rng.randrange(4),)),
                 Allocation(3, 0, ((1, 1), (1, 3)), (1,), (rng.randrange(4),)))
        compare(4, 4, sites, rng.randint(1, 7), known)
    return stats


if __name__ == "__main__":
    gates = sum(_gates(weights, target) for size in range(1, 4)
                for weights in product(range(1, 4), repeat=size) for target in range(1, 5))
    print(json.dumps(dict(exhaustive=_small(), sampled=_random(),
                          equal_ratio=_ratios(), gate_prices=gates, sparse=_strip(2048)), indent=2))
