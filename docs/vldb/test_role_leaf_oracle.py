"""Exhaust complete trees against independent histogram and per-arrival prices."""

from random import Random
from unittest import TestCase

from . import role_leaf_oracle as oracle


def enumerate_trees(v, a, b):
    if not any(v >> p & 1 for p in range(a, b)):
        yield (0,) * (2 * (b - a) + 1)
        return
    for p in range(a, b):
        for left in enumerate_trees(v, a, p):
            for right in enumerate_trees(v, p + 1, b):
                yield tuple(x + 1 for x in left + (0,) + right)


def cost(path, weights):
    return sum(x * w for x, w in zip(path, weights, strict=True))


class Oracle(TestCase):
    def test_all_trees(self):
        random = Random(112233)
        for width in range(3, 8):
            length = 2 * width + 1
            for q in range(1 << (width - 2)):
                v = 1 + (q << 1) + (1 << (width - 1))
                all_paths = set(enumerate_trees(v, 0, width))
                for _ in range(8):
                    reference = random.choice(sorted(all_paths))
                    budgets = [x + random.randint(-1, 3) for x in reference]
                    weights = [random.randrange(5) for _ in budgets]
                    ok = [p for p in all_paths if all(x <= y for x, y in zip(p, budgets, strict=True))]
                    answer = oracle.optimum(v, budgets, weights)
                    if not ok:
                        self.assertIsNone(answer)
                        continue
                    self.assertEqual(answer.uniform, min(cost(p, weights) for p in ok))
                    self.assertEqual(answer.floor, tuple(min(p[y] for p in ok) for y in range(length)))

    def test_an_unseen_gap_still_counts(self):
        weights = [0, 0, 0, 10, 0, 0, 0, 0, 0]
        prices = [4] * 9
        self.assertEqual(oracle.optimum(15, prices, weights).uniform, 10)
        prices[0] = 1
        self.assertEqual(oracle.optimum(15, prices, weights).uniform, 20)
        prices[-1] = 1
        self.assertIsNone(oracle.optimum(15, prices, weights))

    def test_individual_minima_are_not_joint(self):
        unit = [1] * 9
        answer = oracle.optimum(9, [4] * 9, unit)
        self.assertGreater(answer.uniform, sum(answer.floor))
