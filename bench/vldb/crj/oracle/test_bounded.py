"""Compare bounded schedules to independent cuts on original and cloned demands."""
from itertools import product
import random
import unittest

from .bounded import bounded, strips
from .graph import Graph, LimitExceeded, offline
from .rectangle_cut import minimum_rectangle


class BoundedTests(unittest.TestCase):
    def test_residencies_across_orders(self):
        rng = random.Random(73041)
        for i in range(128):
            nodes = range(6)
            edges = [edge for edge in product(nodes, repeat=2) if rng.randrange(5) == 0]
            graph = Graph(nodes, edges)
            rows = [(rng.randrange(7), rng.randrange(7)) for _ in range(24)]
            plus, inverse = bool(i & 1), bool(i & 2)
            reference = offline(graph, rows, plus, inverse)
            for meeting, policy, slots in product((False, True), ("pin", "lru", "reset"), (2, 3, 6, 14)):
                result = bounded(graph, rows, slots, plus=plus, inverse=inverse,
                                 meeting=meeting, policy=policy)
                self.assertEqual(result.answers, reference.decisions)
                self.assertLessEqual(result.peak, slots)
                demands = reference.meeting if meeting else reference.one_sided
                opt, episodes, truncated = result.bounds(demands)
                if slots == 14 and policy != "reset":
                    self.assertEqual(episodes, opt)
                    self.assertLessEqual(truncated, opt)

    def test_one_pin_cures_shared_empty_column_thrashing(self):
        n = 64
        graph = Graph(range(n + 2), [(s, n) for s in range(n)])
        rows = [(s, n + 1) for s in range(n)]
        reference = offline(graph, rows, True, False)
        pinned = bounded(graph, rows, 3)
        reset = bounded(graph, rows, 3, policy="reset")
        self.assertEqual((pinned.work, *pinned.bounds(reference.one_sided)), (2, 1, 1, 1))
        self.assertEqual((reset.work, *reset.bounds(reference.one_sided)), (2 * n, 1, n, n))

    def test_strips_paid_restarts(self):
        rng = random.Random(17067)
        for i in range(80):
            vertices = range(10)
            edges = [e for e in product(vertices, repeat=2) if rng.randrange(6) == 0]
            graph = Graph(vertices, edges)
            left = [rng.randrange(11) for _ in range(i % 12)]
            right = [rng.randrange(11) for _ in range(12 - i % 12)]
            plus, inverse = bool(i & 1), bool(i & 2)
            opt = minimum_rectangle(graph, left, right, plus=plus, inverse=inverse)
            reference = offline(graph, product(left, right), plus, inverse)
            expected = sum(reference.decisions[p] for p in product(left, right))
            small = min(len(set(left)), len(set(right)))
            for slots in (2, 3, 4, 12):
                count, work, q = strips(graph, left, right, slots, plus=plus, inverse=inverse)
                self.assertEqual(count, expected)
                self.assertEqual(q, (small + slots - 2) // (slots - 1))
                repeated = opt.reverse if len(set(left)) < len(set(right)) else opt.forward
                self.assertLessEqual(opt.cost, work)
                self.assertLessEqual(work, 2 * (opt.cost + (q - 1) * sum(repeated.values())))

    def test_limits_refuse_instead_of_truncating(self):
        graph = Graph([0, 1], [(0, 1)])
        with self.assertRaises(ValueError):
            bounded(graph, [(0, 1)], 1)
        with self.assertRaises(ValueError):
            strips(graph, [0], [1], 1)
        with self.assertRaises(LimitExceeded):
            bounded(graph, [(0, 1)], 2, max_events=1)
