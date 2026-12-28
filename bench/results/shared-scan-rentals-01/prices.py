"""Check the price error certificate with independent subset minimization."""

import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from audit import Oracle, balances, brute_cost, online, subsets


def scaled(offers, factor, credit):
    left, right, direct = offers
    return (
        {k: factor * v for k, v in left.items()},
        {k: factor * v for k, v in right.items()},
        [min(x, factor * a) for a, x in zip(direct, credit, strict=True)],
    )


def deficit(edges, ids, offers, factor, credit):
    funded = sum(credit)
    cut = online.cover(edges, ids, *scaled(offers, factor, credit))
    gap = funded - cut.cost
    brute = max(
        sum(credit[i] for i in t) - factor * brute_cost(edges, t, *offers) for t in subsets(ids)
    )
    assert gap == brute >= 0
    return gap


def bill(rental, offers):
    left, right, direct = offers
    return (
        sum(left[k] for k in rental.left)
        + sum(right[k] for k in rental.right)
        + sum(direct[i] for i in rental.singles)
    )


def exercise(scale):
    policy = online.Policy([(0, 0), (0, 1), (1, 0)], (2, 2, 1), lambda s: len(s) <= 1, scale=scale)
    oracle = Oracle(policy)
    states = balances(policy)
    phi = {s: {a: oracle.phi(s, a) for a in oracle.caches} for s in states}
    rates = [
        ({0: 4, 1: 4}, {0: 4, 1: 4}, (2, 2, 1)),
        ({0: 1, 1: 2}, {0: 4, 1: 3}, (2, 2, 1)),
        ({0: 5, 1: 3}, {0: 0, 1: 3}, (1, 2, 1)),
        ({0: 0, 1: 0}, {0: 0, 1: 0}, (0, 0, 0)),
        ({0: 2, 1: 1}, {0: 2, 1: 3}, (0, 1, 1)),
    ]
    stats = Counter()
    for ids in oracle.universe:
        for actual in rates:
            moves = oracle.service(ids, actual)
            for prediction in rates:
                for s in states:
                    v = policy.serve(s, ids, *prediction)
                    x = v.funding.credit
                    misses = ids - v.hits
                    assert all(
                        0 <= z <= h - abs(c)
                        for z, h, c in zip(x, policy.thresholds, s, strict=True)
                    )
                    assert all(x[i] == 0 for i in range(policy.n) if i not in misses)
                    paid = bill(v.rental, actual)
                    full = paid + sum(policy.b[i] for i in v.built)
                    d = deficit(policy.edges, misses, actual, scale, x)
                    correction = scale * (paid - sum(x)) + oracle.beta * d
                    stats["batches"] += 1
                    stats["underfunded"] += int(paid > sum(x))
                    stats["dual_overflow"] += int(d > 0)
                    stats["negative_adjustment"] += int(correction < 0)
                    if prediction == actual:
                        assert correction <= 0 and d == 0
                    for (a, b), price in moves.items():
                        lhs = scale * full + phi[v.state][b] - phi[s][a]
                        baseline = scale * oracle.beta * price
                        assert lhs <= baseline + correction
                        stats["comparisons"] += 1
                        stats["uncorrected_violations"] += int(lhs > baseline)
                        stats["positive_tight"] += int(
                            correction > 0 and lhs == baseline + correction
                        )
                    for k in (1, 2):

                        def budget(t):
                            return sum(k * abs(z) if z < 0 else (k - 1) * z for z in t)

                        assert scale * full + budget(v.state) - budget(s) <= scale * paid + k * sum(
                            x
                        )
    assert all(
        stats[k] > 0
        for k in ("dual_overflow", "negative_adjustment", "underfunded", "uncorrected_violations")
    )
    return dict(stats)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("run without -O")
    example = ({0: 2}, {0: 2, 1: 2}, (2, 2))
    assert deficit([(0, 0), (0, 1)], {0, 1}, example, 1, (2, 2)) == 2
    print(json.dumps({str(k): exercise(k) for k in (1, 2, 4)}, indent=2, sort_keys=True))
