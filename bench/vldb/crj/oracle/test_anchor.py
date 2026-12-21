"""A designated marker needs two paid arrivals, including on a cycle or an endpoint."""
from itertools import product
import unittest

from .cut import Certificate, FREE, minimum
from .graph import Graph, complete, offline
from .rectangle import rectangle
from .rectangle_cut import minimum_rectangle


def selected(graph, left, right, plus, inverse, anchor):
    cells = list(product(set(left), set(right)))
    flat = offline(graph, cells, plus, inverse)
    forward, reverse = graph.orient(inverse)
    costs = {}
    for (s, t), cert in flat.one_sided.items():
        if cert != FREE and anchor not in (s, t):
            a = complete(s, forward, 10_000).arrivals.get(anchor)
            b = complete(t, reverse, 10_000).arrivals.get(anchor)
            if a and b:
                cert = Certificate.witnesses(cert.points[-1][0], cert.points[0][1], [(a, b)])
        costs[s, t] = cert
    return costs, sum(flat.decisions[s, t] for s in left for t in right)


class DesignatedMarker(unittest.TestCase):
    def test_all_three_vertex_graphs(self):
        arcs = list(product(range(3), repeat=2))
        left, right = [0, 0, 1, 3, 4], [1, 1, 3, 4]
        for mask in range(512):
            graph = Graph(range(4), [e for j, e in enumerate(arcs) if mask & (1 << j)])
            for plus, inverse, anchor in product((False, True), (False, True), (0, 1, 2, 4)):
                options = dict(plus=plus, inverse=inverse, anchor=anchor)
                costs, expected = selected(graph, left, right, **options)
                best = minimum_rectangle(graph, left, right, **options)
                best.check(costs)
                self.assertEqual(best.cost, minimum(costs).cost)
                for matched in [False, True]:
                    result = rectangle(graph, left, right, count_only=True, matching=matched, **options)
                    self.assertEqual(result.count, expected)
                    self.assertLessEqual(best.cost, result.work)
                    self.assertLessEqual(result.work, 2 * best.cost)

    def test_shared_first_vertex_is_not_a_free_marker(self):
        graph = Graph(range(5), [(0, 4), (1, 4), (4, 2), (4, 3)])
        fast = minimum_rectangle(graph, [0, 1], [2, 3], anchor=4)
        regular = minimum_rectangle(graph, [0, 1], [2, 3], anchor=3)
        self.assertEqual(fast.cost, 4)
        self.assertGreater(regular.cost, fast.cost)

    def test_reject_unmetered_replay_and_invalid_ids(self):
        graph = Graph(range(3), [(0, 1), (1, 2)])
        with self.assertRaises(ValueError):
            rectangle(graph, [0], [2], anchor=1)
        with self.assertRaises(ValueError):
            minimum_rectangle(graph, [0], [2], anchor=True)
        with self.assertRaises(ValueError):
            rectangle(graph, [0], [2], count_only=True, anchor=-1)


if __name__ == "__main__":
    unittest.main()
