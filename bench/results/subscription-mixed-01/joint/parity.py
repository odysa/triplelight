"""Exact tradeoff from sharing one parity probability per special pair."""

from fractions import Fraction as Q
from itertools import product
from math import prod

from inventory import CAPACITY
from strong import A, B


def local_checks(words):
    count = 0
    for x in range(-CAPACITY, words - CAPACITY + 1):
        odd = x % 2
        if x <= 0:
            assert odd <= -x
        for y in range(-CAPACITY, 1):
            assert 2 * ((1 + x + y) // 2) <= x + odd
            count += 1
    return count


def parity_rows(case, keep, report):
    bill, loads = case.price(keep)
    fixed = {"bills": [bill, bill], "omit": (), "four": [[loads[t]] * 2 for t in A + B]}
    choices = {
        (0, 0): report["neither"],
        (1, 0): report["A_only"],
        (0, 1): report["B_only"],
        (1, 1): [fixed],
    }
    profiles = {}
    for flags, rows in choices.items():
        levels = {}
        for row in rows:
            assert sum(row["bills"]) == 3898 + sum(flags)
            key = tuple(row["omit"])
            assert key not in levels
            odds = [sum((x - CAPACITY) % 2 for x in pair) for pair in row["four"]]
            for i, t in enumerate(A + B):
                if not flags[i // 2]:
                    assert sum(row["four"][i]) == 2 * CAPACITY
                    assert odds[i] == 2 * int(t in key)
            levels[key] = odds
        for i in range(4):
            values = {v[i] for v in levels.values()}
            assert len(values) == (1 if flags[i // 2] else 2)
        profiles[flags] = levels
    return profiles


def interpolate(profiles, required, eps):
    weights = {
        flags: prod(1 - e if hit else e for hit, e in zip(flags, eps, strict=True))
        for flags in profiles
    }
    assert sum(weights.values()) == 1 and min(weights.values()) >= 0
    value = sum(w * Q(3898 + sum(key), 2) for key, w in weights.items())
    assert value == 1950 - sum(eps) / 2
    sets = profiles[required]
    odds = {}
    for omit in sets:
        current = [Q(0)] * 4
        for flags, w in weights.items():
            if not w:
                continue
            assert all(f >= g for f, g in zip(flags, required, strict=True))
            key = tuple(t for t in omit if not flags[int(t in B)])
            assert set(key) <= set(omit)
            for i, p in enumerate(profiles[flags][key]):
                current[i] += w * Q(p, 2)
        odds[omit] = current
    for i, t in enumerate(A + B):
        other = (A + B)[i ^ 1]
        own = {row[i] for omit, row in odds.items() if t not in omit}
        opposite = {row[i] for omit, row in odds.items() if other not in omit}
        assert len(own) == len(opposite) == 1
        assert next(iter(opposite)) - next(iter(own)) == eps[i // 2]
        assert (
            max(row[i] for row in odds.values()) - min(row[i] for row in odds.values())
            == eps[i // 2]
        )
    return value


def aggregate(profiles):
    count = 0
    for flags in profiles:
        for n in range(21):
            budget = Q(n, 8)
            active = 2 - sum(flags)
            tolerance = min(budget / active, Q(1)) if active else Q(0)
            eps = tuple(Q(0) if hit else tolerance for hit in flags)
            assert sum(eps) <= budget
            value = interpolate(profiles, flags, eps)
            assert value == max(1949 + Q(sum(flags), 2), 1950 - budget / 2)
            count += 1
    return count


def verify(case, keep, report):
    profiles = parity_rows(case, keep, report)
    ledger = []
    checks = 0
    grid = [Q(0), Q(1, 4), Q(1, 3), Q(1, 2), Q(3, 4), Q(127, 128), Q(1)]
    for required in profiles:
        for eps in product(*([Q(0)] if hit else grid for hit in required)):
            value = interpolate(profiles, required, eps)
            checks += 1
            if eps in [
                (Q(1, 3), Q(3, 4)),
                (Q(127, 128), Q(1)),
                (Q(0), Q(0)),
            ] and required == (0, 0):
                ledger.append(dict(tolerances=list(map(str, eps)), value=str(value)))
    evidence = []
    for flags, levels in profiles.items():
        for omit, row in levels.items():
            evidence.append(dict(flags=flags, omit=omit, odd_counts_of_two=row))
    return dict(
        profiles=evidence,
        integer_checks=local_checks(case.width * case.height),
        interpolations=checks,
        aggregate_budgets=aggregate(profiles),
        examples=ledger,
    )
