"""Independent cuts, profile enumeration, online witnesses and sparse forest controls."""
from collections import Counter
from itertools import product
import json
from random import Random

from .lifetime_chains_checks import _need
from .lifetime_sparse import Demand, Profile
from .lifetime_sparse_tree import Tree
from .lifetime_typical import _typical, solve


def _sequences():
    codes = set()
    total = 0
    for n in range(1, 9):
        for values in product(range(-1, 3), repeat=n):
            indices = _typical(values, 0, n-1)
            a = tuple(values[i] for i in indices)
            _need(a[0] == values[0] and a[-1] == values[-1], "lost extreme")
            for u, v in zip(indices, indices[1:]):
                low, high = sorted((values[u], values[v]))
                _need(low < high and all(low <= x <= high for x in values[u:v+1]),
                      "overshot a retained step")
            for i in range(len(a)-2):
                for j in range(i+2, len(a)):
                    low, high = sorted((a[i], a[j]))
                    _need(any(x < low or high < x for x in a[i+1:j]), "reducible")
            codes.add(a)
            total += 1
    return dict(words=total, irreducible=len(codes), length=max(map(len, codes)))


def _replay(p, stats):
    opt, order = solve(p, stats=stats)
    d = p.support
    last_i = [-1]*len(d.cols)
    last_j = [-1]*len(d.rows)
    live = peak = 0
    _need(len(order) == len(p.steps) and set(order) == p.steps.keys(), "bad event set")
    for i, j in order:
        _need(last_i[j] < i and last_j[i] < j, "inverted order")
        last_i[j], last_j[i] = i, j
        live += sum(p.steps[i, j])
        peak = max(peak, live)
        if d.rows[i][-1] == j:
            live -= p.fees[0][i]-p.rest[0][i]
        if d.cols[j][-1] == i:
            live -= p.fees[1][j]-p.rest[1][j]
    _need(peak == opt and live == sum(map(sum, p.rest)), "wrong charges")
    return opt


def _profiles(d, rng):
    cols = len(d.cols)
    rows = len(d.rows)
    owners = d.rows+d.cols
    if rows+cols <= 4:
        choices = [((None, 0), *product(line, range(2))) for line in owners]
        for selections in product(*choices):
            costs = {(i, j): (int(selections[i][0] == j),
                              int(selections[rows+j][0] == i)) for i, j in d.positions()}
            keep = [k for _, k in selections]
            yield Profile(d, costs, (keep[:rows], keep[rows:]))
    else:
        for price in (1, 2, 4):
            costs = {cell: (rng.randrange(price+1), rng.randrange(price+1))
                     for cell in d.positions()}
            keep = [[rng.randrange(1+sum(costs[(j, k) if i == 0 else (k, j)][i]
                                          for k in line))
                     for j, line in enumerate(axis)]
                    for i, axis in enumerate((d.rows, d.cols))]
            yield Profile(d, costs, keep)


def _forest(d):
    sides = list(range(len(d.rows)+len(d.cols)))
    for u, j in d.positions():
        a, b = sides[u], sides[len(d.rows)+j]
        if a == b:
            return False
        sides = [a if x == b else x for x in sides]
    return True


def _small():
    rng = Random(7117)
    stats = Counter()
    for m, n in product(range(1, 4), repeat=2):
        pairs = list(product(range(m), range(n)))
        for bits in product(range(2), repeat=m*n):
            try:
                d = Demand(m, n, [e for e, flag in zip(pairs, bits) if flag])
            except ValueError:
                continue
            if not _forest(d):
                try:
                    solve(next(_profiles(d, rng)))
                except ValueError:
                    stats["cyclic"] += 1
                    continue
                raise ArithmeticError("accepted a cycle")
            stats["forests"] += 1
            for p in _profiles(d, rng):
                observed = _replay(p, stats)
                _need(observed == p.oracle(), "ideal mismatch")
                stats["profiles"] += 1
                stats["positive_retention"] += int(any(map(any, p.rest)))
    return dict(stats)


def _hidden(h):
    tree = Tree(h)
    rng = Random(22586)
    winners = {v: 2*v+rng.randrange(2) for v in range(1, tree.size)}
    stats = Counter()
    p = tree.oracle(winners)
    peak = _replay(p, stats)
    _need(peak == 2, "branch construction")
    return dict(height=h, requests=len(p.steps), peak=peak, **stats)


def _binary(h):
    n = (1 << h)-1
    match = {(v, n-1-v) for v in range(n)}
    other = {(v, n-1-(v-1)//2) for v in range(1, n)}
    d = Demand(n, n, sorted(match | other))
    prices = {p: (1, 1) if p in match else (0, 0) for p in d.positions()}
    p = Profile(d, prices, ((0,)*n,)*2)
    stats = Counter()
    peak = _replay(p, stats)
    if h <= 3:
        _need(peak == p.oracle(), "small binary tree")
    return dict(height=h, requests=len(prices), peak=peak, **stats)


def _interleave():
    d = Demand(2, 4, [(0, 0), (0, 1), (1, 2), (1, 3)])
    charge = {p: (0, 2-p[1]%2) for p in d.positions()}
    p = Profile(d, charge, ((0, 0), (0, 1, 0, 1)))
    opt = _replay(p, Counter())
    _need(opt == 2 == p.oracle(), "serial component order")
    return dict(serial=3, optimum=opt)


if __name__ == "__main__":
    print(json.dumps(dict(sequences=_sequences(), small=_small(), interleaving=_interleave(),
                          binary=[_binary(h) for h in range(1, 10)],
                          hidden=[_hidden(h) for h in (3, 7, 11)]),
                     sort_keys=True, indent=2))
