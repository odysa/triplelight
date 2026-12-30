"""Exact verification of a stronger arbitrary-advice lower bound."""

from collections import Counter
from fractions import Fraction as F
from functools import lru_cache
from itertools import pairwise, product
from math import comb


def value(prior, gamma):
    """Return normalized discounted success upper bound and block masses."""
    q = len(prior) - 1
    weight = [F(p, sum(prior) * comb(q, i)) for i, p in enumerate(prior)]
    v = weight
    for u in range(1, q + 1):
        v = [
            max((x + y) / gamma, max(comb(u, j) * weight[a + j] for j in range(u + 1)))
            for a, (x, y) in enumerate(pairwise(v))
        ]
    return v[0], weight


def verify():
    gamma = F(6, 5)
    t = 5
    factors = []
    total = F(1)
    for q, k, left in [
        (13, 314, [3330, 4954, 6406, 7800, 8667, 9750, 9965]),
        (14, 1, [3793, 5091, 6364, 7636, 8400, 9333, 9800, 9600]),
    ]:
        prior = [left[min(i, q - i)] for i in range(q + 1)]
        v, _ = value(prior, gamma)
        ratio = 1 / (v * gamma**t)
        factors.append(dict(q=q, k=k, prior=prior, v=str(v), ratio=str(ratio)))
        total *= ratio**k
    assert sum(x["k"] * x["q"] for x in factors) == 4096
    assert (1 << 640) < total < (1 << 641)
    return dict(gamma=str(gamma), t=t, n=4096, factors=factors, necessary_advice_bits=641)


def verify_tiny_trees(atoms, outcomes, mass, gamma, v, z):
    count = 0
    n = len(atoms[0])

    @lru_cache(None)
    def best(states, budget):
        freq = Counter()
        for h in states:
            freq[outcomes[h]] += mass[h]
        win = max(freq.values())
        if budget:
            for i in range(n):
                a = tuple(j for j in states if not atoms[j][i])
                b = tuple(j for j in states if atoms[j][i])
                if a and b:
                    win = max(win, best(a, budget - 1) + best(b, budget - 1))
        return win

    for budget in range(n + 1):
        success = best(tuple(range(len(atoms))), budget)
        assert success <= gamma**budget * v * z
        count += 1
    best.cache_clear()
    return count


def tiny():
    """Direct optimization over all exact-depth bit trees and most likely sum outputs."""
    count = 0
    for q, r in [(2, 2), (2, 3), (3, 3)]:
        n = q + r
        atoms = list(product((0, 1), repeat=n))
        outcomes = [(sum(x[:q]), sum(x[q:])) for x in atoms]
        for gamma in [F(6, 5), F(3, 2), F(7, 4)]:
            v, w = value(list(range(1, q + 2)), gamma)
            z, y = value(list(range(2 * r + 1, 0, -2)), gamma)
            mass = [w[g] * y[h] for g, h in outcomes]
            assert sum(mass) == 1

            count += verify_tiny_trees(atoms, outcomes, mass, gamma, v, z)
    return count


if __name__ == "__main__":
    from json import dumps

    print(
        dumps(
            dict(certificate=verify(), tiny_decision_tree_caps=tiny()), sort_keys=True, indent=2
        )
    )
