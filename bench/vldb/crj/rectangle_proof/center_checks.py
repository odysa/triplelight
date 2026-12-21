"""Check the speculative event window and hold ordered inputs fixed across policies."""
from collections import Counter
from dataclasses import asdict
from itertools import product
import json
from math import gcd

from ..oracle.cut import minimum
from .center import MAX, POLICIES, solve
from .center_cases import lower, matrix, trap, upper
from .layer_checks import verify
from .rectangle_checks import _staircase
from .window_units import chains


def controls(graph, left, right, *, inverse=False, charge=None, count=None):
    if charge is None:
        points = {(s, t): _staircase(graph, set(), s, t, True, inverse, "meeting")
                  for s, t in product(left, right)}
        charge = minimum(points).cost
    if count is None:
        closure = graph.closure(left, True, inverse)
        count = sum(x * y for s, x in left.items() for t, y in right.items() if t in closure[s])
    runs = {policy: solve(graph, left, right, inverse=inverse, policy=policy) for policy in POLICIES}
    base = runs["probe"].paid
    for policy, result in runs.items():
        verify(result.price, charge)
        if result.count != count or not charge <= result.paid <= 2 * charge:
            raise ArithmeticError((count, charge, result))
        if policy != "row":
            change = abs(result.paid - base)
            smaller = min(result.paid, base) - result.compulsory
            if change > min(smaller, result.early):
                raise ArithmeticError(("unstable prefix", policy, base, result))
        if policy == "guarded":
            if (4 * result.early > result.compulsory or
                    5 * result.paid > 6 * base or 6 * result.paid < 5 * base):
                raise ArithmeticError(("guarded ratio", base, result))
    if runs["match"].paid != runs["center"].paid:
        raise ArithmeticError("bulk exclusion changed physical events")
    return count, charge, runs


def exhaustive():
    totals = {p: Counter() for p in POLICIES}
    cases = 0
    for mask in range(512):
        graph = matrix(3, mask)
        for right in ({1: 1, 2: 5, 3: 2}, {1: 4, 3: 1}):
            left = {1: 7, 2: 2, 3: 1}
            _, opt, runs = controls(graph, left, right)
            _, opposite, reverse = controls(graph, right, left, inverse=True)
            if opt != opposite or runs != reverse:
                raise ArithmeticError(("transpose disagreement", mask, right, runs, reverse))
            cases += 1
            for plan, row in runs.items():
                baseline = runs["probe"].paid
                totals[plan].update(events=row.paid, calls=row.calls, bulk=row.bulk,
                                    optimal=row.paid == opt, cheaper=row.paid < baseline,
                                    costlier=row.paid > baseline, exact=row.price.combined == opt,
                                    weak=row.price.combined < row.paid // 2)
    return dict(graphs=512, forward_products=cases, transposes=cases, forward_only=totals)


def endpoints(a, b):
    # k multiple of a makes both widths integral, even for a near b.
    k = 4 * a
    allowance = 4 * k
    opening = 4 * k * b // a
    prices = []
    for label, data in (("upper", upper(2 * k * (b - a) // a, k - 2)),
                        ("lower", lower(2 * k * b // a - 2, k + 1))):
        base = solve(*data, policy="probe")
        guard = solve(*data, policy="guarded", guard=(a, b))
        expected = opening + allowance, opening + 2 * allowance
        if label == "lower":
            expected = expected[::-1]
        count = 3 if label == "upper" else (k + 1) ** 2
        if ((base.paid, guard.paid) != expected or guard.early != allowance
                or guard.compulsory != opening or base.count != count or guard.count != count):
            raise ArithmeticError(("missed endpoint", a, b, label))
        prices.append(dict(case=label, n=len(data[1]), baseline=base.paid, guarded=guard.paid))
    return dict(numerator=a, denominator=b, common=opening, early=allowance, prices=prices)


def failures():
    output = []
    for length, collision in product((3, 9, 64, 256), (False, True)):
        count, opt, rows = controls(*trap(length, collision))
        e = 2 * length + 1
        baseline = 2 * e + 4 + 8 * collision
        if (opt != 2 * e + 1 or count != 1 + collision or rows["probe"].paid != baseline
                or rows["match"].paid != 2 * opt or rows["capped"].paid != baseline):
            raise ArithmeticError("trap formula disagrees")
        output.append(dict(length=length, collision=collision, optimum=opt,
                           variants={k: asdict(v) for k, v in rows.items()}))
    return output


def boundaries():
    g, (u, v) = chains(4, 2, False)
    left = dict.fromkeys(u, 1)
    right = dict.fromkeys(v, 1)
    refused = complete = 0
    for policy in POLICIES:
        full = solve(g, left, right, policy=policy)
        for cap in range(full.paid + 1):
            trial = solve(g, left, right, policy=policy, cap=cap)
            if trial.paid > cap or (trial.count is None) != (cap < full.paid):
                raise ArithmeticError("partial result claimed")
            verify(trial.price, 40)
            refused += trial.count is None
            complete += trial.count is not None
    for axis in ({2: 0}, {2: MAX + 1}, {3: 1, 2: 1}, {2: True}):
        try:
            solve(g, axis, right)
        except ValueError:
            continue
        raise ArithmeticError("malformed factor accepted")
    if solve(g, {}, right).count or solve(g, {2: MAX}, {min(right): 1}).count != MAX:
        raise ArithmeticError("empty or boundary mass")
    try:
        solve(g, {2: MAX}, {min(right): 2})
    except OverflowError:
        return dict(refused=refused, complete=complete, invalid=4, overflow=1)
    raise ArithmeticError("unrepresentable scalar")


if __name__ == "__main__":
    print(json.dumps(dict(exhaustive=exhaustive(), failures=failures(), limits=boundaries(),
                          tight=[endpoints(a, b) for b in range(2, 13) for a in range(1, b)
                                 if gcd(a, b) == 1]), indent=2, sort_keys=True))
