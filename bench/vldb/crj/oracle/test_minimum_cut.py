"""Exercise the finite directed cut interface independently of prefix compilation."""

from itertools import product
from random import Random
import unittest

from .cut import minimum_cut, residual_cut


class DirectedCut(unittest.TestCase):
    def test_all_vertex_partitions(self):
        rng = Random(71178)
        for n in range(2, 9):
            for _ in range(10):
                arcs = [(rng.randrange(n), rng.randrange(n), rng.randrange(20)) for _ in range(5 * n)]
                value, side = minimum_cut(n, iter(arcs))
                self.assertTrue(0 in side and 1 not in side)
                self.assertEqual(value, sum(w for i, j, w in arcs if i in side and j not in side))
                costs = []
                for interior in product((False, True), repeat=n - 2):
                    selected = (True, False, *interior)
                    costs.append(sum(w for i, j, w in arcs if selected[i] and not selected[j]))
                self.assertEqual(value, min(costs))

    def test_residual_closure_describes_all_minima(self):
        rng = Random(10036)
        for n in range(2, 10):
            for _ in range(35):
                arcs = [(rng.randrange(n), rng.randrange(n), rng.randrange(4)) for _ in range(2 * n)]
                price, implications = residual_cut(n, iter(arcs))
                self.assertEqual(len(implications), n)
                self.assertEqual(price, minimum_cut(n, arcs)[0])
                for interior in product((False, True), repeat=n - 2):
                    selected = (True, False, *interior)
                    closed = all(not selected[i] or all(selected[j] for j in adjacent)
                                 for i, adjacent in enumerate(implications))
                    actual = sum(w for i, j, w in arcs if selected[i] and not selected[j])
                    self.assertEqual(closed, actual == price)

    def test_empty_parallel_and_large_integers(self):
        self.assertEqual(minimum_cut(2, []), (0, frozenset([0])))
        huge = 2**97
        self.assertEqual(minimum_cut(2, [(0, 0, 8), (0, 1, 0), (0, 1, huge), (0, 1, 17), (1, 0, 20)]),
                         (huge + 17, frozenset([0])))

    def test_invalid_domain(self):
        for n in (-1, 0, 1, 2.0, True):
            with self.assertRaises(ValueError):
                minimum_cut(n, [])
        for edge in ((0, 1, -1), (0, 1, False), (0.0, 1, 4), (-1, 0, 2), (2, 1, 9), (1, 2, 1)):
            with self.assertRaises(ValueError):
                minimum_cut(2, [edge])
