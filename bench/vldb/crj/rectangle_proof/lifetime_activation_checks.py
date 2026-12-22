"""Independent finite checks for signed transfer and dense sparse-growth prices."""
from collections import Counter
from itertools import product
import json
from random import Random

from .lifetime_activation import Activation
from .lifetime_separable import transfer
from .lifetime_sparse import Demand, Profile


def _cellwise(x, y, cap, top, left):
    inside = list(top)
    right = []
    for i, b in enumerate(y):
        current = left[i]
        for j, a in enumerate(x):
            current = inside[j] = a+b <= cap and (current or inside[j])
        right.append(current)
    return inside, right


def _boundary():
    stats = Counter()

    def check(x, y, cap, top, left):
        actual = transfer(x, y, cap, top, left)
        if _cellwise(x, y, cap, top, left) != actual:
            raise ArithmeticError(("boundary", x, y, cap, top, left))
        stats.update(cases=1, positions=len(x)*len(y), exits=sum(map(sum, actual)))

    # Include the first port error found while deriving the transposed query.
    check([0, 0, 1, 0], [2, 0, 0, 0], 2, [False, False, False, True], [False]*4)
    for n, m in ((4, 4), (3, 5), (2, 6)):
        for x in product(range(3), repeat=n):
            for y in product(range(3), repeat=m):
                for e in range(n):
                    check(x, y, 2, [i == e for i in range(n)], [False]*m)
    rng = Random(131)
    for _ in range(30_000):
        n, m = rng.randint(1, 30), rng.randint(1, 30)
        x = [rng.randrange(-10, 14) for _ in range(n)]
        y = [rng.randrange(-10, 14) for _ in range(m)]
        check(x, y, rng.randint(-5, 15), [not rng.randrange(3) for _ in range(n)],
              [not rng.randrange(3) for _ in range(m)])
    return stats


def _partition(d, edges):
    n, m = d.n, d.m
    columns = [set() for _ in range(n)]
    for i, j, _, _ in edges:
        columns[j].add(i)

    def invoice(start, end):
        seen = set().union(*columns[start:end])
        return m+(end-start)*(1+len(seen))

    prices = [0]
    for j in range(1, n+1):
        prices.append(min(prices[i]+invoice(i, j) for i in range(j)))
    cuts = d.ranges()
    greedy = sum(invoice(a, b) for a, b in zip(cuts, cuts[1:]))
    if greedy > 3*prices[-1]:
        raise ArithmeticError("partition estimate")
    return greedy, prices[-1]


def _quotes():
    rng = Random(394)
    stats = Counter()
    for sample in range(4_000):
        m, n = rng.randint(1, 6), rng.randint(1, 6)
        demand = Demand(m, n, product(range(m), range(n)))
        entries = {p: (rng.randrange(8), rng.randrange(10)) if not rng.randrange(sample % 12+1)
                   else (0, 0) for p in demand.positions()}
        rest = [0]*m, [0]*n
        if sample % 3:
            base = Profile(demand, entries, rest)
            for trial, fees in zip(rest, base.fees, strict=True):
                for i, amount in enumerate(fees):
                    trial[i] = rng.randrange(amount+1)
        profile = Profile(demand, entries, rest)
        points = [(*p, *v) for p, v in entries.items() if sum(v)]
        expected = profile.oracle()
        solver = Activation(m, n, points, rest)
        for width in [*range(1, n+1), None]:
            if solver.possible(expected-1, width=width) or not solver.possible(expected, width=width):
                raise ArithmeticError(("decision", m, n, points, expected, width))
            stats.update(thresholds=2)
        if solver.exact() != expected:
            raise ArithmeticError("wrong peak")
        greedy, optimum = _partition(solver, points)
        stats.update(profiles=1, greedy=greedy, optimum=optimum,
                     changed=int(greedy > optimum), uncharged=int(not points))
    return stats


if __name__ == "__main__":
    print(json.dumps(dict(transfer=_boundary(), prices=_quotes()), indent=2))
