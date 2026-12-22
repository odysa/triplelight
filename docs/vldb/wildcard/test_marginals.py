"""Exact small integer oracles for the singleton projection floor."""

from collections import defaultdict
from itertools import combinations_with_replacement, product
import unittest

from . import marginals


class Balance(unittest.TestCase):
    def test_all_integer_multisets(self):
        checked = 0
        for base in range(6):
            options = defaultdict(list)
            for masks in combinations_with_replacement(range(8), base):
                counts = tuple(sum(bool(mask & (1 << i)) for mask in masks) for i in range(3))
                options[counts].append([masks.count(i) for i in range(8)])
            self.assertEqual(len(options), (base + 1)**3)
            for missing, candidates in options.items():
                for u in product([1, 2, 5], repeat=3):
                    cells = marginals.balance(base, missing, u)
                    self.assertIn(cells, candidates)
                    self.assertEqual(marginals.price(cells, u), min(marginals.price(c, u) for c in candidates))
                    checked += 1
        self.assertEqual(checked, 11907)

    def test_large_and_absent_edges(self):
        n = 2**150 + 1
        self.assertEqual(marginals.balance(n, [n - 1], [n]), [1, n - 1])
        self.assertEqual(marginals.balance(n, [2, n - 1], [5, 9]), [0, 1, n - 2, 1])
        self.assertEqual(marginals.stages([2, 1], [[0, 4]]), dict(local=2, totals=8, singles=8, masks=8))
        self.assertEqual(marginals.stages([2, 1, 1, 1], [[7], [7]]),
                         dict(local=2, totals=2, singles=14, masks=50))
        self.assertEqual(marginals.stages([0, 0, 0, 0], [[0], [0]]),
                         dict(local=0, totals=0, singles=0, masks=0))

    def test_invalid(self):
        for missing, costs in [([3], [1]), ([1], []), ([1], [0]), ([1] * 4, [2] * 4)]:
            with self.assertRaises(ValueError):
                marginals.balance(2, missing, costs)
