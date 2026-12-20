"""Mutually cited truths require at least one independent first proof."""
import unittest

from ..oracle.graph import Graph
from ..prefixes.refine import Budget
from .ground import _obstruction
from .ground_checks import check, solve
from .order_checks import gadget
from .sink_checks import wheel


class Grounding(unittest.TestCase):
    def test_a_chain_with_an_escape_vs_an_unfounded_set(self):
        # Each outer list is disjunctive, each tuple conjunctive.
        self.assertEqual(_obstruction({0: [(1,)], 1: [(0, 2), (2,)]}), ())
        self.assertEqual(set(_obstruction({0: [(1,)], 1: [(0, 2)]})), {0, 1})
        self.assertEqual(set(_obstruction({0: [(1,), (2,)], 1: [(0,)], 2: [(3,)], 3: [(2,)]})), {2, 3})

    def test_positive_cycle_needs_a_first_witness(self):
        graph, rows = wheel(3, 5, 1)
        for width in (1, 4):
            result = check(graph, rows+rows, True, False, width)
            self.assertEqual((result["branches"], result["lower"]), (4, 7))
            root = [x for x in result["history"] if x["branch"] == 1][-1]
            self.assertEqual((root["cost"], root["conflict"]), (3, 3))

    def test_all_negative_joint_cycle(self):
        graph = Graph(range(6), [(0, 1), (1, 2), (2, 0), (3, 5), (5, 4), (4, 3)])
        for width in (1, 4):
            result = check(graph, [(0, 3), (1, 4), (2, 5)], True, False, width)
            self.assertEqual((result["branches"], result["lower"]), (4, 14))

    def test_feedback_set_reduction(self):
        graph, core, leaves, t, rank = gadget(3, [(0, 1), (0, 2), (1, 2)])
        rows = [(s, t) for s in leaves+core]
        result = check(graph, rows, True, False, 2)
        self.assertEqual(result["lower"], 9+2*(rank-3))
        self.assertGreater(result["branches"], 3)

    def test_unseen_dag_links_can_still_improve_the_order(self):
        from .sink import run
        from .sink_checks import orders

        graph = Graph(range(5), [(0, 3), (1, 3), (2, 2), (2, 3), (2, 4), (3, 4)])
        rows = [(2, 4), (2, 3), (3, 4)]
        for width in (1, 4):
            c, actual = run(graph, rows, True, False, width)
            costs = {p: v.cost for p, v in orders(graph, rows, True, False, width)}
            self.assertEqual((c.events, c.live, costs[tuple(actual)]), (6, 0, 4))
            self.assertEqual(costs[tuple(rows[::-1])], 3)
            self.assertEqual(check(graph, rows, True, False, width)["lower"], 3)

    def test_empty_unknown_and_mixed_diagonals(self):
        for known in (False, True):
            graph = Graph([0], [], known)
            for rows in ([], [(0, 0), (1, 1), (1, 0)]):
                for plus in (True, False):
                    check(graph, rows, plus, True, 1)

    def test_early_stops_report_only_certified_bounds(self):
        graph, rows = wheel(3, 5, 1)
        for reason, options in (("passes", dict(budget=Budget(passes=1))),
                                ("extra_events", dict(budget=Budget(extra_events=0))),
                                ("intersection_checks", dict(budget=Budget(intersections=0))),
                                ("branches", dict(max_branches=1)),
                                ("frontier", dict(max_frontier=2))):
            result = solve(graph, rows, True, False, 1, **options)
            self.assertEqual((result["stopped"], result["exact"]), (reason, False))
            self.assertLessEqual(result["lower"], 7)
            self.assertGreaterEqual(result["upper"], 7)
        with self.assertRaises(ValueError):
            solve(graph, rows, True, False, 1, max_frontier=0)
