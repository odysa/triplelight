"""Tiny adaptive responses to the prefix-support adversary."""
from fractions import Fraction as F
import unittest
from functools import cache
from itertools import combinations, permutations, product

from . import group_random as games, group_random_report as batches, group_split as split


def adaptive(instance, excess, *, ordered):
    """Branch on the actual positive amount observed at each inspected label.

    Every input in the dual support has all its excess in the first s+1
    incumbent labels. Later probes are uninformative. None of the mandatory
    probes ever has excess here. A policy must still decide correctly outside
    this support, so partial mass is inconclusive until mandatory exhaustion.
    """
    value, _, prior = split.prefix_pair(instance)
    labels = list(instance.labels())
    base = instance.cap-instance.s

    @cache
    def best(possible, taken, through, mass):
        weight = sum(prior[i] for i in possible)
        if mass == excess:
            return weight*(labels[taken[-1]][2]+len(taken))
        result = weight*(base+len(taken))
        if len(taken) == instance.s:
            return result
        for j in range(instance.s+1):
            if j in taken or ordered and j < through:
                continue
            if instance.charged and taken and labels[j][0] < labels[taken[-1]][0]:
                continue
            by_weight = {}
            for i in possible:
                x = 0 if i < j else excess-i if i == j else 1
                by_weight.setdefault(x, []).append(i)
            attempt = sum(best(tuple(ids), taken+(j,), j+1, mass+x) for x, ids in by_weight.items())
            result = min(result, attempt)
        return result

    ids = tuple(i for i, w in enumerate(prior) if w)
    baseline = sum(prior[i]*labels[i][1] for i in ids)
    response = best(ids, (), 0, 0)-baseline
    best.cache_clear()
    return value, response


def subsets(instance, order):
    """Every possible positive support through s+1 occupied labels on a tiny game."""
    labels = list(instance.labels())
    cost = {i: labels[i][2]+j for j, i in enumerate(order, 1)}
    fallback = instance.cap-instance.s+len(order)
    for n in range(1, instance.s+2):
        for support in combinations(range(len(labels)), n):
            decision = max(cost.get(i, fallback) for i in support)
            yield support, decision-labels[max(support)][1]


class SplitRegret(unittest.TestCase):
    def test_arbitrary_precommitted_orders_and_every_tiny_support(self):
        for charged in (False, True):
            instance = games.Game(5, (4, 3), 2, charged)
            labels = list(instance.labels())
            value, policy, adversary = split.prefix_pair(instance)
            expected = {}
            for n in range(instance.s+1):
                for order in permutations(range(len(labels)), n):
                    if charged and [labels[i][0] for i in order] != sorted(labels[i][0] for i in order):
                        continue
                    payoff = dict(subsets(instance, order))
                    lower = sum(w*payoff[tuple(range(i+1))] for i, w in enumerate(adversary))
                    self.assertGreaterEqual(lower, value)
                    if order == tuple(range(n)):
                        for support, loss in payoff.items():
                            expected[support] = expected.get(support, F())+loss*policy[n]
            self.assertEqual(max(expected.values()), value)

    def test_increasing_adaptive_policies_and_perfect_information_about_the_prior(self):
        for charged, weaker in [(True, F(12535381, 226981)), (False, F(10192285, 195112))]:
            instance = batches.panel(4, charged)
            value, restricted = adaptive(instance, 6, ordered=True)
            _, reordered = adaptive(instance, 6, ordered=False)
            self.assertEqual(restricted, value)
            self.assertEqual(reordered, weaker)
            self.assertLess(reordered, value)

    def test_sparse_clipping_preserves_a_proper_distribution(self):
        value, policy, adversary = split.prefix_pair(games.Game(6, (1, 5, 5), 2, True))
        self.assertEqual(value, F(17, 3))
        self.assertEqual(policy, [F(2, 3), 0, F(1, 3)])
        self.assertEqual(adversary, [0, F(2, 3), F(1, 3)])
        with self.assertRaises(ValueError):
            split.prefix_pair(games.Game(8, (7, 6), 9, True))

    def test_split_over_the_first_two_labels_breaks_the_triangular_bound(self):
        instance = batches.panel(32)
        law = list(games.systematic(batches.triangle(instance)))
        self.assertEqual(split.exposure(instance, law), (521, 2))
        self.assertLess(games.review(instance, law)[0], 387)
        self.assertLess(split.proof(instance), 466)

    def test_every_admissible_tiny_word_distribution_including_zero_incumbent_words(self):
        count = pooled = 0
        for m in range(2, 6):
            for width in range(2, 7):
                for counts in product(range(width), repeat=m):
                    p = sum(counts)
                    q = m*width-p
                    if p <= q:
                        continue
                    last = max(i for i, n in enumerate(counts, 1) if n)
                    for credit in range(1, min(m, p+last-q-m)):
                        case = games.Game(width, counts, credit, True)
                        value, policy, _ = split.prefix_pair(case)
                        self.assertLessEqual(value, case.cap)
                        count += 1
                        pooled += 0 in policy
        self.assertEqual((count, pooled), (7608, 33))
