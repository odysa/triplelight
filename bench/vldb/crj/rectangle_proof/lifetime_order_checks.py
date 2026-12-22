"""Enumerate actual partner orders to check release timing extrema independently."""
from collections import Counter
from itertools import product
from random import Random

from .lifetime_monge import Monge


def _orders(m, n):
    active = [0]*m
    history = []

    def advance():
        if active[-1] == n:
            yield tuple(history)
            return
        for i, j in enumerate(active):
            if j == n or i and active[i-1] <= j:
                continue
            active[i] += 1
            history.append((i, j))
            yield from advance()
            history.pop()
            active[i] -= 1

    yield from advance()


def _replay(m, n, fees, rest, order):
    rows, cols = [0]*m, [0]*n
    high = live = done = 0
    cuts = []
    for i, j in order:
        a, b = fees[i*n+j]
        rows[i] += a
        cols[j] += b
        live += a+b
        high = max(high, live)
        if j == n-1:
            if i < m-1:
                cuts.append(done)
            live -= rows[i]-rest[0][i]
        if i == m-1:
            done += 1
            live -= cols[j]-rest[1][j]
    return high, tuple(cuts)

def _compare(d, plans, fees, rest, stats):
    m, n = d.m, d.n
    runs = [_replay(m, n, fees, rest, plan) for plan in plans]
    for cap in range(sum(map(sum, fees))+1):
        expected = {cuts for price, cuts in runs if price <= cap}
        actual = d.bounds(cap)
        if not expected:
            if actual is not None:
                raise ArithmeticError("impossible budget")
            continue
        mins = tuple(min(v) for v in zip(*expected, strict=True))
        maxs = tuple(max(v) for v in zip(*expected, strict=True))
        if mins not in expected or maxs not in expected or actual != list(zip(mins, maxs)):
            raise ArithmeticError(("bad extrema", fees, rest, cap, expected, actual))
        for i, (lo, hi) in enumerate(actual):
            stats["holes"] += hi-lo+1-len({x[i] for x in expected})
            stats["forced"] += lo+n-1-hi
            stats["flexible"] += hi-lo
        stats.update(feasible=1, unique=int(mins == maxs))
    stats.update(profiles=1, orders=len(plans))

def orders():
    stats = Counter()
    charges = list(product(range(2), repeat=2))
    for m, n in ((1, 1), (1, 3), (3, 1), (2, 3), (3, 2)):
        plans = list(_orders(m, n))
        for fees in product(charges, repeat=m*n):
            points = [(*divmod(i, n), x, y) for i, (x, y) in enumerate(fees) if x+y]
            rest = [0]*m, [0]*n
            _compare(Monge(m, n, points, rest), plans, fees, rest, stats)

    rng = Random(148)
    for m, n in ((3, 3), (3, 4), (4, 3), (4, 4)):
        plans = list(_orders(m, n))
        for _ in range(8 if m*n == 16 else 64):
            points, fees = [], []
            rest = [0]*m, [0]*n
            for i, j in product(range(m), range(n)):
                x, y = rng.randint(0, 3), rng.randint(0, 4)
                fees.append((x, y))
                if x+y:
                    points.append((i, j, x, y))
                rest[0][i] += rng.randint(0, x)
                rest[1][j] += rng.randint(0, y)
            _compare(Monge(m, n, points, rest), plans, fees, rest, stats)
    return stats
