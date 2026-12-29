"""Small abstract histogram tests. These do not assert rooted-graph realizability."""

import argparse
import sys
from fractions import Fraction as F
from itertools import combinations, combinations_with_replacement, product
from math import ceil, lcm
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from certificates import (
    GAME,
    dot,
    envelope,
    games,
    impossible_to_beat,
    require,
    rows,
    tickets,
)
from exclusion import exclude


def test_integers():
    prefixes = 0
    for etc in combinations_with_replacement(range(7), 7):
        vals, total = [], 0
        for slope in reversed(etc):
            total += slope
            vals.append(total)
        for k in range(1, 7):
            lower = tuple(envelope({k: vals[k - 1], 7: total}))
            require(all(a <= b for a, b in zip(lower, vals, strict=True)), "bad integer envelope")
            prefixes += 1
    return prefixes


def pair_score(j, m, u, e, x, y):
    return max(F(j * u + (m - j) * y, m * u), F(j * x + (m - j) * e, m * e))


def test_pairs():
    # (singletons, doubletons) induce endpoint coordinates (u,e).
    costs = [(a + b, a + 2 * b) for a, b in product(range(9), repeat=2) if a + b]
    counters = pairs = 0
    for (u, x), (y, e) in product(costs, repeat=2):
        if u >= y or x <= e:
            continue
        pairs += 1
        p = F((y - u) * e, (y - u) * e + (x - e) * u)
        v = (p * u + (1 - p) * y) / u
        require(v == (p * x + (1 - p) * e) / e, "unbalanced solution")
        q = lcm((v * u).denominator, (v * e).denominator)
        require(p.denominator % q == 0, "wrong necessary multiple")
        constraints = [((u, y), u), ((x, e), e)]
        for m in range(1, 13):
            exact = min(pair_score(j, m, u, e, x, y) for j in range(m + 1))
            require((exact == v) == (m % p.denominator == 0), "ticket exactness")
            require(impossible_to_beat(m, exact, constraints, 2), "bad exclusion")
            require(
                not impossible_to_beat(m, exact + F(1, 1000000), constraints, 2), "false exclusion"
            )
            delta = max(F(y - u, 2 * u), F(x - e, 2 * e)) / m
            require(pair_score(int(m * p + F(1, 2)), m, u, e, x, y) <= v + delta, "rounded bound")
            d, w = x - e, y - u
            budget = m * (d * u + w * x)
            relaxed = sorted(
                {F(n, m * b) for b in (u, e) for n in range(ceil(v * m * b), ceil(exact * m * b) + 1)}
            )
            lower = next(t for t in relaxed if d * int(t * m * u) + w * int(t * m * e) >= budget)
            require(v <= lower <= exact and (lower == v) == (m % q == 0), "bad integral floor")
            counters += int(lower < exact)
    return pairs, counters


def test_triples():
    costs = [
        (a + b + c, a + 2 * b + 2 * c, a + 2 * b + 3 * c)
        for a, b, c in product(range(2), repeat=3)
        if a + b + c
    ]
    cases = 0
    for cols in combinations(costs, 3):
        constraints = [(row, min(row)) for row in zip(*cols, strict=True)]
        for m in range(1, 9):
            exact = min(
                max(F(dot(row, (x, y, m - x - y)), m * b) for row, b in constraints)
                for x in range(m + 1)
                for y in range(m + 1 - x)
            )
            require(impossible_to_beat(m, exact, constraints, 3), "bad triple exclusion")
            require(
                not impossible_to_beat(m, exact + F(1, 10**6), constraints, 3),
                "false triple exclusion",
            )
            cases += 1
    return cases


def examples():
    # U+E prices 14 on A, B, C. Same exact b=(5,7), v=7/6, q=6.
    A, B, C = (5, 9), (7, 7), (6, 8)
    require(all(sum(t) == 14 for t in (A, B, C)), "incorrect face")
    require(tuple(7 * a + 5 * b for a, b in zip(A, B, strict=True)) == (70, 98), "12-ticket table")
    require(tuple(a + 5 * c for a, c in zip(A, C, strict=True)) == (35, 49), "6-ticket table")
    require(impossible_to_beat(6, F(7, 6) + F(1, 10**6), [((5, 7), 5), ((9, 7), 7)], 2), "6 on A,B")
    # At width 5, A has two singletons and a triple. B has one singleton and two doubles.
    h1, h2 = (3, 4, 5, 5, 5), (3, 5, 5, 5, 5)
    require(tuple(envelope({1: 3, 5: 5})) == h1 and h1[1] != h2[1], "width example")

    # A bounded bit budget cannot sample a probability of 3/5 exactly.
    def ratio(m):
        return min(max(F(3 * m - j, 2 * m), F(3 * m + j, 3 * m)) for j in range(m + 1))

    require(ratio(5) == F(6, 5) < ratio(6) and ratio(10) == ratio(5), "divisibility example")


def reject(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError("accepted changed certificate")


def mutations(g, b, v):
    row = b[0]
    reject(g.budget, row | {"known": "1"}, 1)
    reject(g.budget, row | {"integer_floor": row["witness_upper"]}, 1)
    reject(g.budget, row | {"allocation": "1,1,1"}, 1)
    reject(exclude, g, 1, F(row["witness_upper"]))
    allocation = tickets(v[0], 1, len(g.hist))
    reject(g.upper, allocation, F(row["integer_floor"]))
    reject(tickets, v[0] | {"cuts_zero_based": "0*1,0*1"}, 2, len(g.hist))
    reject(tickets, v[0] | {"cuts_zero_based": "-1*1"}, 1, len(g.hist))


def challenge(path):
    b = rows("budget.tsv")
    v = rows("visible.tsv")
    cases = tested = 0
    for i, g in enumerate(games(path)):
        common = lcm(*g.b)
        scaled = [
            tuple(a * (common // c) for a, c in zip(col, g.b, strict=True))
            for col in g.active.values()
        ]
        for j in range(3):
            m = 2**j
            best = None
            for plans in combinations_with_replacement(scaled, m):
                value = max(map(sum, zip(*plans, strict=True)))
                best = value if best is None else min(best, value)
                tested += 1
            require(F(best, m * common) == F(v[9 * i + j]["upper"]), "brute-force discrepancy")
            cases += 1
        if len(g.axes) == 3:
            mutations(g, b[9 * i :], v[9 * i :])
    require((tested, cases) == (230247, 60), "coverage")
    print(
        "Checked",
        tested,
        "multisets on",
        cases,
        "small public budgets and rejected fourteen changes.",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--game", type=Path, default=GAME)
    args = parser.parse_args()
    examples()
    n, gaps = test_pairs()
    checks = (test_integers(), n, 12 * n, gaps, test_triples())
    require(checks == (10296, 176, 2112, 165, 280), "small-case coverage")
    print("Verified integral interpolation and abstract histogram games.")
    challenge(args.game)
