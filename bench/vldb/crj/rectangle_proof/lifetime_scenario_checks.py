"""Enumerate hidden allocation outcomes independently of adjusted prices."""
from collections import Counter
from fractions import Fraction
from itertools import accumulate, permutations
import json

from .lifetime_adaptive import price
from .lifetime_matching import _words
from .lifetime_order_checks import _orders
from .lifetime_release import pairs
from .lifetime_scenarios import Product, Scenarios


def _prices(p, order):
    """Replay actual partner times on every split assignment."""
    n = p.n
    at = {cell: t for t, cell in enumerate(order)}
    if (len(at) != n*n or any(at[i, j] <= max(at.get((i-1, j), -1), at.get((i, j-1), -1))
                              for i, j in at)):
        raise ArithmeticError("illegal visits")
    delta = [0]*(n*n+1)
    delta[0] = p.fixed
    pending = [0]*(n*n)
    for i, j in enumerate(p.mask):
        left, right = at[i, n-1], at[n-1, j]
        delta[at[i, 0]] += p.seed
        delta[at[0, j]] += p.seed
        delta[left+1] -= p.seed-p.keep
        delta[right+1] -= p.seed-p.keep
        delta[at[i, j]] += p.ticket
        delta[max(left, right)+1] -= p.ticket
        for t in range(at[i, j], min(left, right)+1):
            pending[t] |= 1 << j
    trials = list(zip(accumulate(delta[:-1]), pending, strict=True))
    return [max(value+p.ticket*(bits & mask).bit_count() for value, bits in trials)
            for mask in range(1 << n)]


def _regret(actual, opt):
    return (max(x-y for x, y in zip(actual, opt, strict=True)),
            max(Fraction(x, y) for x, y in zip(actual, opt, strict=True)))


def _direct(p, stats):
    n = p.n
    paths = _orders(n, n) if n <= 3 else (pairs(w) for w in _words(n))
    table = [_prices(p, plan) for plan in paths]
    opt = list(map(min, zip(*table, strict=True)))
    penalties = [_regret(row, opt) for row in table]
    oracle = Scenarios(p)
    if oracle.base != opt[0] or oracle.single != [opt[1 << i] for i in range(n)]:
        raise ArithmeticError("singleton optima")
    for i, (result, word) in enumerate((oracle.regret(), oracle.ratio())):
        direct = _regret(_prices(p, pairs(word)), opt)[i]
        if direct != result or result != min(row[i] for row in penalties):
            raise ArithmeticError(("regret", p, i, result, direct))
    stats.update(profiles=1, orders=len(table), histories=len(table)*len(opt),
                 pruned=oracle.screened, labels=n)
    if p.seed == 0:
        for relative in (False, True):
            predicted = min(row[int(relative)] for row in penalties)
            if price(p, relative)[0] != predicted:
                raise ArithmeticError("unit matching game")


def _examples():
    cases = (
        ("scalar4", Product((2, 3, 1, 0), 2192, 0, 5440, 71014)),
        ("scalar8", Product((0, 1, 2, 5, 7, 6, 4, 3), 2192, 0, 5440, 78958)),
        ("scalar32", Product(tuple(range(32)), 2192, 0, 5440, 189342)),
        ("proof32", Product(tuple(range(32)), 5408, 3216, 5440, 282774)),
        ("delayed", Product((3, 1, 2, 0, 4), 1, 1, 1)),
        ("proof_prices", Product((3, 1, 2, 0, 4), 5408, 3216, 5440)))
    for name, p in cases:
        oracle = Scenarios(p)
        regret, order = oracle.regret()
        ratio, relorder = oracle.ratio()
        row = dict(name=name, fixed=p.fixed, base=oracle.base, screened=oracle.screened,
                   single=oracle.single, regret=regret, order=order,
                   ratio=str(ratio), ratio_order=relorder)
        if regret:
            gap, n = price(p)
            value, m = price(p, True)
            row.update(adaptive=gap, adaptive_ratio=str(value), states=[n, m])
        else:
            row.update(adaptive=0, adaptive_ratio="1", states=[0, 0])
        yield row


def _play(split):
    start = [(0, j) for j in range(4)]
    first_col = [(i, 0) for i in range(1, 4)]
    row = [(1, j) for j in range(1, 5)]
    column = [(i, 1) for i in range(1, 5)]
    if not split & 8:
        prefix = start+first_col+[(4, 0)]+column+[(0, 4)]+row[1:]
    elif not split & 1:
        prefix = start+[(0, 4)]+first_col+row+[(4, 0)]+column[1:]
    else:
        prefix = start+[(0, 4)]+first_col+[(4, 0)]+row+column[1:]
    return prefix+[(i, j) for i in range(2, 5) for j in range(2, 5)]


def _probe():
    p = Product((3, 1, 2, 0, 4), 1, 1, 1)
    values = Counter()
    for bits in range(32):
        cost = _prices(p, _play(bits))[bits]
        if cost != p.optimum(bits) or cost != 13+int(bool(bits & 4) or bits & 11 == 11):
            raise ArithmeticError(("physical probes", bits, cost))
        values[cost] += 1
    return values


if __name__ == "__main__":
    summary = Counter()
    for side in range(1, 5):
        for pattern in permutations(range(side)):
            for params in ((0, 0, 1, 0), (3, 0, 5, 0), (1, 1, 1, 17),
                           (5, 2, 3, 1), (2, 1, 6, 45)):
                _direct(Product(pattern, *params), summary)
    print(json.dumps(dict(small=summary, probes=_probe(), examples=list(_examples())), indent=2))
