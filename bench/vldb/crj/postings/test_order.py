"""Advice charges are separate from the paired execution they can guide."""
import unittest

from ..oracle.graph import Graph, LimitExceeded
from .order_checks import advised, cover, gadget
from .sink_checks import wheel
from .spoke_order import width_one


class AdvisedOrder(unittest.TestCase):
    def test_ordered_cycle_prefers_the_hidden_anchor(self):
        for winner in range(3):
            g, rows = wheel(3, 4, winner)
            sources = [s for s, _ in rows]
            plan = width_one(g, sources, rows[0][1])
            self.assertEqual((plan.cost, plan.cycles, plan.order[0]), (6, 1, sources[winner]))
            self.assertGreater(plan.profile_events, plan.cost)
            advised(g, sources, rows[0][1], True, False)

    def test_negative_cycle_and_shared_reverse_exhaustion(self):
        edges = [(0, 0), (0, 1), (1, 0)] + [(i, 2) for i in range(3, 10)]
        g = Graph(range(10), edges)
        # First source has a self-loop. It is the cheaper cycle break,
        # because its direct and seed-complete costs differ by two.
        plan = width_one(g, [1, 0], 2)
        self.assertEqual((plan.cost, plan.order, plan.forward), (7, (0, 1), {0: 5, 1: 2}))
        small = Graph(range(3), edges[:3])
        plan = width_one(small, [0, 1], 2)
        self.assertEqual((plan.cost, plan.reverse), (1, 1))

    def test_free_rows_are_available_without_profiles(self):
        for plus in (True, False):
            empty = Graph([0], [], False)
            plan = width_one(empty, [0, 0, 1], 0, plus)
            self.assertEqual((plan.order, plan.cost, plan.profile_events), ((0, 1), 0, 0))
            self.assertEqual(width_one(empty, [], 0, plus).order, ())
        with self.assertRaises(LimitExceeded):
            width_one(Graph([0], []), [0], 0, max_events=0)

    def test_vertex_cover_projection_and_degree_split(self):
        star = [(0, 1), (0, 2), (0, 3)]
        g, core, leaves, _, rank = gadget(4, star)
        self.assertEqual((len(core), len(leaves), rank), (5, 3, 18))
        self.assertTrue(all(len(g.forward[v]) == 2 for v in core))
        for w in (2, 4):
            self.assertEqual(cover(3, [(0, 1), (0, 2), (1, 2)], w)["cover"], 2)
        with self.assertRaises(ValueError):
            gadget(3, [(0, 1)])
