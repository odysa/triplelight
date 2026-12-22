"""Independent all-orders test for immediate worst-case memory prices."""
from collections import Counter
from fractions import Fraction
from itertools import product
from random import Random

from .lifetime_offers import ReleaseOrders
from .lifetime_sparse import Demand, Profile


def _orders(d, paid=()):
    if len(paid) == sum(map(len, d.rows)):
        yield paid
        return
    for i, row in enumerate(d.rows):
        for j in row:
            if (i, j) in paid:
                continue
            if all((t, j) in paid for t in d.cols[j] if t < i):
                yield from _orders(d, paid+((i, j),))
            break


def _complete(d, obs, target, delta):
    steps = dict.fromkeys(d.positions(), (0, 0))
    rest = ([0]*len(d.rows), [0]*len(d.cols))
    for (i, j), (a, b, x, y) in obs.items():
        steps[i, j] = a, b
        if x:
            rest[0][i] = x
        if y:
            rest[1][j] = y
    steps[target] = delta
    return Profile(d, steps, rest)


def _frontier(d, profile, orders, target):
    points = set()
    i, j = target
    for order in orders:
        active = False
        paid = peak = seen = 0
        for cell in order:
            if cell == target:
                active = True
            paid += sum(profile.steps[cell])
            peak = max(peak, paid)
            if active:
                seen = max(seen, paid)
                if cell in ((i, d.rows[i][-1]), (d.cols[j][-1], j)):
                    active = False
            paid -= profile.ends[cell]
        points.add((peak, seen))
    return tuple(sorted((p, g) for p, g in points if not any(q <= p and h <= g
                        and (q, h) != (p, g) for q, h in points)))


def _test(rng, d, stats):
    solver = ReleaseOrders(d)
    orders = tuple(_orders(d))
    prefixes = {}
    for order in orders:
        for index, cell in enumerate(order):
            prefixes.setdefault(frozenset(order[:index]), set()).add(cell)
    units = {cell: (rng.randrange(8), rng.randrange(8)) for cell in d.positions()}
    rest = [0]*len(d.rows), [0]*len(d.cols)
    profile = Profile(d, units, rest)
    for residue, fees in zip(rest, profile.fees, strict=True):
        for i, qty in enumerate(fees):
            residue[i] = rng.randrange(qty+1)
    profile = Profile(d, units, rest)
    for keys, options in prefixes.items():
        obs = {p: profile.pay(*p)[:4] for p in keys}
        live = sum(sum(profile.steps[p])-profile.ends[p] for p in keys)
        offer = solver.tolls(obs)
        if set(offer) != options:
            raise ArithmeticError("lost next move")
        for cell in sorted(options):
            free = _complete(d, obs, cell, (0, 0))
            brute = _frontier(d, free, orders, cell)
            expected = offer[cell].frontier
            if expected != brute:
                raise ArithmeticError(("different exposures", expected, brute, units, keys, cell))
            choice = offer[cell]
            goal = max([Fraction(1)]+[Fraction(live+p-g, p) for p, g in brute if p])
            if choice.ratio != goal:
                raise ArithmeticError("different minimax quote")
            q = choice.amount
            lower = min(_complete(d, obs, cell, pair).oracle() for pair in ((q, 0), (0, q)))
            if not lower or Fraction(live+q, lower) != goal:
                raise ArithmeticError("unattainable price")
            for pair in ((0, 0), (1, 1), (11, 3)):
                lower = _complete(d, obs, cell, pair).oracle()
                if live+sum(pair) > goal*lower:
                    raise ArithmeticError("split pulse beats price")
            stats.update(offers=1, sweeps=len(orders), tradeoffs=int(len(brute) > 1))
    stats.update(supports=1, orders=len(orders), cuts=len(prefixes))


def verify():
    stats = Counter()
    rng = Random(503)
    for m, n in product(range(1, 4), repeat=2):
        cells = list(product(range(m), range(n)))
        for mask in range(1, 1 << len(cells)):
            edges = [p for k, p in enumerate(cells) if mask >> k & 1]
            if any(len(set(line)) != size for line, size in zip(zip(*edges), (m, n), strict=True)):
                continue
            _test(rng, Demand(m, n, edges), stats)
    return stats


if __name__ == "__main__":
    print(verify())
