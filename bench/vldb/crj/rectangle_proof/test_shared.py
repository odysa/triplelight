"""Shared-source certificates under physical charging and fixed cursor prefixes."""
from fractions import Fraction
from itertools import product
import unittest

from .shared_checks import obstruction, random_trials
from .shared_cut import frontier, powerset
from .shared_keys import Instance, schedule
from .shared_lower import consistency, supports, uniform
from .walks import Snapshot


class PhysicalContinuations(unittest.TestCase):
    def test_scope_errors(self):
        g = Snapshot(range(3), [(0, 1), (1, 2)])
        with self.assertRaises(ValueError):
            Instance(g, [(0, 2)], {0: [2]})
        task = Instance(g, [(0, 2)], {0: [1]})
        with self.assertRaises(ValueError):
            list(frontier(task, max_products=1))
        with self.assertRaises(ValueError):
            powerset(task, max_keys=1)
        with self.assertRaises(ValueError):
            schedule(task, Fraction(7, 6))

    def test_identical_root_and_repeated_keys(self):
        g = Snapshot(range(3), [(0, 0), (0, 1), (1, 2)])
        pairs = [(0, 2), (0, 2), (0, 0)]
        requests = Instance(g, pairs, {0: [0, 0]})
        result, answers = schedule(requests, Fraction(1))
        self.assertEqual(answers, [True, True, True])
        self.assertGreater(result.conflicts, 0)
        self.assertEqual(powerset(requests), (3, 3))

    def test_prices_and_two_shared_frontiers(self):
        graph = Snapshot(range(4), [(0, 1), (0, 2), (1, 3), (2, 3)])
        tasks = [(0, 3), (0, 2), (0, 3)]
        for plus, meeting in product((False, True), repeat=2):
            instance = Instance(graph, tasks, {0: [1, 2]}, plus=plus, meeting=meeting,
                                price={(0, 1, None): 5, (1, 3, None): 3})
            plans = list(frontier(instance))
            self.assertEqual((plans[0].total, min(p.total for p in plans)), powerset(instance))
            self.assertEqual(min(p.total for p in plans), 1)
            rates = {(0, 0): Fraction(1, 3), (2, 1): Fraction(1, 7)}
            trial, signs = schedule(instance, Fraction(1), speeds=rates)
            self.assertTrue(all(signs))
            self.assertLessEqual(trial.cost, 4 * 7)

    def test_zero_length_and_positive_reachability(self):
        g = Snapshot(range(3), [(0, 1)])
        demands = [(0, 0), (0, 1), (2, 2)]
        for plus in (False, True):
            instance = Instance(g, demands, {0: [1]}, plus=plus)
            stats, signs = schedule(instance, Fraction(2, 3))
            self.assertEqual(signs, [not plus, True, not plus])
            self.assertEqual(stats.purchases > 0, plus)

    def test_logical_pair_counterexample(self):
        row = obstruction(8, 8)
        opt = row["optimum"]
        self.assertEqual(row["methods"]["logical"]["cost"], 8 * 21 + opt)
        for key in ("clocks", "quota"):
            self.assertEqual(row["methods"][key]["cost"], 2 * opt - 1)

    def test_small_ordered_cases(self):
        self.assertEqual(random_trials(100, 1342)["cases"], 100)
        self.assertEqual(consistency(2, 7)["alternatives"], 48)
        self.assertEqual(uniform((2, 2, 1))["ratios"], ["2", "2", "3"])
        self.assertEqual(supports((2, 1, 1), (1, 3, 2))["normals"], 256)
