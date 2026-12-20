"""Exhaustive allocation checks independent of concave convolution."""

import itertools
import unittest

if __package__:
    from .pos_budget import Allocation, relaxed_twice
else:
    from pos_budget import Allocation, relaxed_twice


def value(gains, plan):
    return sum((0, a, a + b)[count] for (a, b), count in zip(gains, plan))


class BudgetTests(unittest.TestCase):
    def test_exhaustive_two_read_instances(self):
        items = list(itertools.product(range(3), repeat=2))
        for n in range(5):
            for gains in itertools.product(items, repeat=n):
                best = [0] * (2 * n + 1)
                for plan in itertools.product(range(3), repeat=n):
                    k = sum(plan)
                    best[k] = max(best[k], value(gains, plan))
                allocation = Allocation(gains)
                self.assertEqual(allocation.values, best)
                self.assertEqual(allocation.splits, sorted(allocation.splits))
                gaps = [u - 2 * b for u, b in zip(relaxed_twice(gains), best)]
                self.assertGreaterEqual(min(gaps), 0)
                self.assertLessEqual(max(gaps), max([0] + [b - a for a, b in gains]))
                for k, optimum in enumerate(best):
                    result = allocation.plan(k)
                    self.assertEqual(sum(result), k)
                    self.assertEqual(value(gains, result), optimum)

    def test_one_unsupported_cap_and_argument_validation(self):
        gains = [(1, 9)]
        allocation = Allocation(gains)
        self.assertEqual(allocation.values, [0, 1, 10])
        self.assertEqual(relaxed_twice(gains), [0, 10, 20])
        with self.assertRaises(ValueError):
            allocation.plan(3)
        with self.assertRaises(ValueError):
            Allocation([(-1, 1)])
