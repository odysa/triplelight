"""Minimum root count and minimum prefix work need not agree."""
from itertools import product
import unittest

from .cover import root_cover, run
from .graph import Graph, LimitExceeded


class RootCoverTests(unittest.TestCase):
    def test_all_three_by_three_role_graphs_including_mixed_covers(self):
        cells = list(product(range(3), repeat=2))
        for mask in range(512):
            demand = [p for i, p in enumerate(cells) if mask >> i & 1]
            expected = min(bits.bit_count() for bits in range(64)
                           if all((bits >> s | bits >> (t+3)) & 1 for s, t in demand))
            for transposed in (True, False):
                left, right = root_cover(demand, transposed)
                self.assertTrue(all(left[s] or right[t] for s, t in demand))
                self.assertEqual(sum(left.values()) + sum(right.values()), expected)

    def test_minimum_root_cost_can_have_unbounded_prefix_cost(self):
        graph = Graph(range(1004), [(0, v) for v in range(3, 1004)])
        # The unique minimum cover chooses the source. Two incoming
        # list ends certify both negatives with two events instead.
        for prefer in (True, False):
            answers, size, work = run(graph, [(0,1), (0,2), (0,2)], True, False, prefer)
            self.assertEqual((size, work), (1, 2003))
            self.assertEqual(answers, {(0,1): False, (0,2): False})
        with self.assertRaises(LimitExceeded):
            run(graph, [(0,1), (0,2)], True, False, limit=2002)

    def test_free_cells_and_positive_cycles(self):
        graph = Graph(range(3), [(0,1), (1,0)])
        query = [(0,0), (1,1), (2,2), (3,3)]
        for prefer, inverse in product([False, True], repeat=2):
            self.assertEqual(run(graph, query, False, inverse, prefer),
                             ({p: p[0] != 3 for p in query}, 0, 0))
            self.assertEqual(run(graph, query, True, inverse, prefer)[0],
                             {p: p[0] < 2 for p in query})
