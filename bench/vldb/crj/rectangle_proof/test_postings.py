"""Check guarded posting replay across role collisions and delivery orders."""
from random import Random
import unittest

from .postings import compare, equality
from .walks import Snapshot


class PostingChecks(unittest.TestCase):
    def test_four_request_regression(self):
        for meeting in (False, True):
            result = equality(1, 0, meeting)
            self.assertEqual((result["purchased"], result["union"], result["seal"]), (20, 21, 22))

    def test_sharp_delivery_bound_and_reduced_demands(self):
        for width in (1, 3, 5, 11):
            for depth in (1, 2, 7):
                for meeting in (False, True):
                    result = equality(width, depth, meeting)
                    self.assertEqual(result["seal"], 2 * result["union"] - result["purchased"])
                    self.assertLess(result["reduced_seal"], result["reduced_union"])

    def test_random_graphs_self_loops_and_overlapping_factors(self):
        rng = Random(84922)
        for _ in range(100):
            n = rng.randrange(1, 10)
            nodes = list(range(n))
            edges = [(u, v) for u in nodes for v in nodes if rng.random() < .18]
            graph = Snapshot(nodes, edges)
            rows = [(rng.randrange(n + 1), rng.randrange(n + 1)) for _ in range(40)]
            for meeting in (False, True):
                compare(graph, rows, meeting=meeting, inverse=bool(rng.randrange(2)),
                        plus=bool(rng.randrange(2)))

    def test_no_edges_absent_and_active_domain(self):
        rows = [(0, 0), (0, 2), (2, 2)]
        graph = Snapshot([0, 1], (), known=False)
        ordinary, seal = compare(graph, rows, meeting=True, plus=False)
        self.assertEqual(ordinary.answers, [True, False, False])
        self.assertFalse(seal.paid)
        graph = Snapshot([0, 1], ())
        ordinary, _ = compare(graph, rows, meeting=True)
        self.assertEqual(ordinary.answers, [False, False, False])
        self.assertGreater(len(ordinary.paid), 0)
