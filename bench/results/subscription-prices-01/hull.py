"""Find a mixture certifying the best real prices, or a direction to try.

Discovery uses exact arithmetic. Acceptance does not trust the simplex,
the implications, the candidate prices, or this module's cost estimates.
"""

from fractions import Fraction
from math import gcd, lcm

from columns import profiles
from compact import groups, matrix
from envelope import LIMIT, fresh


def maximize(cost, bounds):
    """Maximize cost times x under A x <= b and x >= 0, starting at zero.

    Dictionary columns contain variables outside the basis and a final
    constant. Slack prices come from their final reduced costs. Bland's
    rule prevents cycling. This is an offline routine for small faces.
    """
    n = len(cost)
    values = [*map(Fraction, cost), Fraction()]
    table = [[*map(Fraction, row), Fraction(cap)] for row, cap in bounds]
    assert all(len(row) == n + 1 and row[n] >= 0 for row in table)
    basic = list(range(n, n + len(table)))
    other = list(range(n))
    while any(x > 0 for x in values[:-1]):
        enter = min((k for k, x in enumerate(values[:-1]) if x > 0), key=other.__getitem__)
        leave = min(
            (k for k, v in enumerate(table) if v[enter] > 0),
            key=lambda k: (table[k][-1] / table[k][enter], basic[k]),
        )
        chosen = table[leave]
        pivot = chosen[enter]
        chosen[enter] = Fraction(1)
        chosen[:] = [v / pivot for v in chosen]
        sparse = [(j, v) for j, v in enumerate(chosen) if v]
        for row in [*table, values]:
            if row is chosen or not row[enter]:
                continue
            a, row[enter] = row[enter], Fraction()
            for j, x in sparse:
                row[j] -= a * x
        basic[leave], other[enter] = other[enter], basic[leave]
    solution = dict(zip(basic, (v[-1] for v in table), strict=True))
    reduced = dict(zip(other, values[:-1], strict=True))
    xs = [solution.get(k, 0) for k in range(n)]
    prices = [-reduced.get(n + i, 0) for i in range(len(table))]
    assert min(xs + prices, default=0) >= 0
    assert sum(x * v for x, v in zip(xs, cost, strict=True)) == -values[-1]
    assert sum(y * cap for y, (_, cap) in zip(prices, bounds, strict=True)) == -values[-1]
    return xs, prices


def normalized(rates):
    """Smallest integral step in the same direction."""
    mult = lcm(*(v.denominator for v in rates))
    whole = [int(v * mult) for v in rates]
    divisor = gcd(*whole)
    assert divisor
    return [x // divisor for x in whole]


def support(problem, profile, rates):
    """Require equality on all positive-price cuts, in expectation."""
    rows, caps, edges = matrix(problem, profile)
    paid = [t for t, p in enumerate(rates) if p]
    keys = sorted(set(groups(profile).values()))
    if min(caps) < 0:
        t = caps.index(min(caps))
        return None, [int(t == j) for j in range(len(caps))]
    # Keep only the strongest right side of each possibly binding row.
    # Retain an actual cut index for lifting the dual prices.
    budgets = {}
    for t, (row, cap) in enumerate(zip(rows, caps, strict=True)):
        if sum(row.values()) > cap:
            key = tuple(row[k] for k in keys)
            budgets[key] = min((cap, t), budgets.get(key, (cap, t)))
    bounds = [(key, cap) for key, (cap, _) in budgets.items()]
    for k in keys:
        bounds.append((tuple(int(j == k) for j in keys), 1))
    for a, b in sorted(edges):
        bounds.append((tuple((j == a) - (j == b) for j in keys), 0))
    cost = [sum(rows[t][k] for t in paid) for k in keys]
    x, mu = maximize(cost, bounds)
    prob = dict(zip(keys, x, strict=True))
    assert all(0 <= v <= 1 for v in x) and all(prob[a] <= prob[b] for a, b in edges)
    slack = [
        cap - sum(prob[j] * a for j, a in row.items())
        for row, cap in zip(rows, caps, strict=True)
    ]
    assert min(slack) >= 0
    if any(slack[t] for t in paid):
        delta = [-int(p > 0) for p in rates]
        for (_, t), price in zip(budgets.values(), mu[: len(budgets)], strict=True):
            delta[t] += price
        return None, normalized(delta)
    return prob, None


def mixture(problem, profile, prob):
    """Threshold a common uniform variable. Tied bits stay together."""
    _, forced, _ = profile
    rep = groups(profile)
    choices = []
    prev = Fraction(0)
    for level in sorted({*prob.values(), Fraction(1)} - {0}):
        hits = forced | {j for j, k in rep.items() if prob[k] >= level}
        starts = sorted(problem.before[j] for j in hits)
        choices.append([str(level - prev), starts])
        prev = level
    return choices


def improve(problem, rates):
    """Try the best feasible integral step on the proposed ray."""
    changes = []
    for _ in range(9):
        profile = min(profiles(problem, rates), key=lambda g: g[0])
        current = profile[0]
        probs, direction = support(problem, profile, rates)
        if probs is not None:
            return rates, changes, mixture(problem, profile, probs)
        trials = []
        for m in range(1, LIMIT + 1):
            candidate = [p + m * d for p, d in zip(rates, direction, strict=True)]
            if not all(0 <= p <= LIMIT for p in candidate):
                break
            trials.append((fresh(problem, candidate), -m, candidate))
        if not trials or max(trials)[0] <= current:
            break
        best, step, rates = max(trials)
        changes.append(
            dict(
                before=current,
                after=best,
                step=-step,
                direction=[[i, v] for i, v in enumerate(direction) if v],
            )
        )
    raise ValueError("no certificate found in the bounded search")
