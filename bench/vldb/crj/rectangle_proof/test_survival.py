"""Audit survival probabilities, guard slack and repeated witness reassignment."""
from fractions import Fraction
from itertools import product
from random import Random
import unittest

from .renewal import evaluate
from .survival import price
from .survival_checks import distribution, fixture, _experiment


class Survival(unittest.TestCase):
    def test_weighted_primal_and_dual_with_explicit_matrix(self):
        rng = Random(2026)
        for n in range(7):
            for _ in range(30):
                sets = [set(rng.sample(range(5), rng.randrange(1, 6))) for _ in range(n)]
                rewards = [rng.randrange(11) for _ in range(n)]
                result = price(sets, rewards)
                matrix = {(i, j): Fraction(len(set.intersection(*sets[i:j + 1])), len(sets[i]))
                          for i in range(n) for j in range(i, n)}
                for j in range(n):
                    used = sum(result.packing[i] * matrix[i, j] for i in range(j + 1))
                    all_mass = sum(result.misses[i] * matrix[i, j] for i in range(j + 1))
                    self.assertLessEqual(used, 1)
                    self.assertEqual(all_mass, 1)
                    dual = sum(result.dual[i] * matrix[j, i] for i in range(j, n))
                    self.assertGreaterEqual(dual, rewards[j])
                self.assertEqual(result.misses, distribution(sets))
                for include in product((False, True), repeat=n):
                    kept = [i for i, ok in enumerate(include) if ok]
                    masses = distribution([sets[i] for i in kept])
                    value = sum(p * rewards[i] for i, p in zip(kept, masses, strict=True))
                    self.assertLessEqual(value, result.upper)

    def test_disabling_an_early_draw_can_cost_more(self):
        full = price([{1}, {1, 2}, {1}])
        partial = price([{1, 2}, {1}])
        self.assertEqual((full.expected, full.upper, partial.expected), (1, Fraction(3, 2), Fraction(3, 2)))

    def test_survival_bound_can_be_strict_for_fixed_subsequences(self):
        rows = [{0}, {1}, {0, 1, 2}, {1}]
        values = [price([v for v, ok in zip(rows, mask, strict=True) if ok]).expected
                  for mask in product((False, True), repeat=4)]
        self.assertEqual(max(values), 2)
        self.assertEqual(price(rows).upper, Fraction(8, 3))

    def test_geometric_misses_with_one_persistent_witness(self):
        for width in range(1, 6):
            for n in (1, 5, 16):
                sets = [{0, *(i * width + j for j in range(1, width))} for i in range(n)]
                proof = price(sets)
                self.assertEqual(proof.expected, width * (1 - Fraction(width - 1, width) ** n))

    def test_invalid_requests(self):
        with self.assertRaises(ValueError):
            price([{1}, set()])
        with self.assertRaises(ValueError):
            price([{1}], [-1])

    def test_reassignments_retain_exact_events(self):
        graph, a, b = fixture(12, False, False, 0)
        profile = _experiment(graph, a, b, True, False, range(6))
        self.assertLess(Fraction(profile["expected"]), profile["sparse"])
        left, right = [(s, 1) for s in a], [(t, 1) for t in b]
        trial = evaluate(graph, left, right, budget=profile["events"] - 1, seed=8)
        self.assertEqual((trial.failure, trial.count), ("budget", None))
