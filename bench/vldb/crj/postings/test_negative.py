"""The proof boundary between delivered prefixes and frontier shortcuts."""
import json
import unittest

from ..oracle.graph import Cursor, Graph
from .balanced import predict
from .closure import Observed
from .negative import report, screen
from .report import RESULTS


class NegativeChecks(unittest.TestCase):
    def test_recompute_ledger(self):
        actual = report(RESULTS)
        self.assertEqual(actual, json.loads((RESULTS / "closure" / "report.json").read_bytes()))

    def test_sealed_negative_can_invalidate_a_delivery_lower_bound(self):
        # b0 -> b1 -> b2 -> b3 -> {t1,t2,t3}, disjoint from three
        # starts pointing to h with three outgoing leaves.
        edges = [(0, 1), (1, 2), (2, 3), (3, 4), (3, 5), (3, 6)]
        edges += [(7, 10), (8, 10), (9, 10), (10, 11), (10, 12), (10, 13)]
        graph = Graph(range(14), edges)
        view = Observed()
        closed = set()
        for s, t, count in ((0, 6, 9), (7, 4, 9), (8, 5, 2), (9, 6, 2)):
            f = Cursor(s, graph.forward)
            for i in range(count):
                view.event(i, s, t, "f", f, f.step())
            if s == 0:
                self.assertIn(t, f.arrived)
                view.decide(count, s, t, ("forward", True))
            elif s == 7:
                self.assertTrue(f.done)
                closed = f.arrived | {s}
                self.assertNotIn(t, closed)
                view.decide(count, s, t, ("exhaust", False))
            else:
                self.assertTrue(set(f.pending) <= closed)
                self.assertNotIn(t, closed | f.arrived)
                view.decide(count, s, t, ("seal", False))
        view.finish()
        evidence = screen(view)
        self.assertEqual((evidence["visits"], evidence["incomplete"]), (18, 0))
        self.assertEqual((view.events, evidence["costs"]["0,1"]["lower"]), (22, 27))
        self.assertLessEqual(evidence["costs"]["1,0"]["lower"], view.events)

    def test_packing_corruption_and_absent_property(self):
        view = Observed()
        predict(Graph([1, 2], []), [(1, 2)], True, False, True, audit=view)
        self.assertEqual(view.verify(view.packing()), dict(lower=1, support=1))
        for witness in ([(0, 1, 2, 2)], [(0, 2, 1, 1)], [(1, 1, 2, 1)], [(0, 1, 2, 1)]*2):
            with self.assertRaises(ValueError):
                view.verify(witness)
        view = Observed()
        predict(Graph([1], [], False), [(1, 1), (1, 2)], False, True, True, audit=view)
        self.assertFalse(view.negative)
        self.assertEqual(screen(view)["costs"]["1,0"]["lower"], 0)
