"""Distinguish paid proof systems, strict witness descent and unsupported shortcuts."""
import unittest

from ..oracle.graph import Graph, LimitExceeded
from .sign_checks import both_axes, common, ring
from .signs import MODELS, PRICES, Problem
from .sink_price_checks import PRICES as TARIFFS, _optima


def complete(graph, rows, lengths, width=1, plus=True, inverse=False):
    problem = Problem(graph, rows, plus, inverse, width)
    return problem.inspect(dict.fromkeys(problem.profiles, 0) | lengths)[2]


class SignSystems(unittest.TestCase):
    def test_grounded_order_cut_matches_prefix_enumeration(self):
        for graph, rows in (ring(2, 1), ring(2, 1, chain=True), common(1, 1)):
            problem = Problem(graph, rows, True, False, 4)
            with self.assertRaises(LimitExceeded):
                problem.optimize(limit=1)
            exact, _ = problem.optimize()
            ordered = _optima(graph, rows, True, False, 4)
            self.assertEqual(exact["chronology"], [ordered[TARIFFS.index(p)] for p in PRICES])
            self.assertEqual(len({r[0] for r in exact.values()}), 1)

    def test_two_axes_need_all_middle_facts(self):
        graph, rows = both_axes()
        plan = Problem(graph, rows, True, False, 1)
        lengths = dict.fromkeys(plan.profiles, 2)
        self.assertEqual(plan.inspect(lengths), (12, 12, {"simultaneous", "coupled", "combined"}))
        lengths["r", 4] -= 1
        self.assertFalse(plan.inspect(lengths)[2])
        self.assertFalse(complete(graph, rows[:-1], {k: 2 for k in lengths if k[1] not in (2, 5)}))

    def test_a_tentative_component_is_not_an_anchor(self):
        rows = [(0, 2), (1, 2)]
        # Only 0 has a complete cut. 1 has an uninspected path to 2.
        graph = Graph(range(3), [(0, 1), (1, 0), (1, 2)])
        self.assertFalse(complete(graph, rows, {("f", 0): 2, ("f", 1): 1}))
        # Dropping 3 on overflow or treating its absent demand as a
        # negative would infer two false answers on this true component.
        graph = Graph(range(4), [(0, 1), (0, 3), (3, 2), (1, 0)])
        for w in (1, 4):
            self.assertFalse(complete(graph, rows, {("f", 0): 3, ("f", 1): 2}, w))
            self.assertEqual(complete(graph, rows, {("f", 0): 6, ("f", 1): 2}, w), set(MODELS))

    def test_physical_direct_meeting_and_nonempty_returns_take_priority(self):
        # The middle of the direct edge would require a false backwards path.
        g = Graph(range(2), [(0, 1)])
        self.assertEqual(complete(g, [(0, 1), (1, 0)],
                                  {("f", 0): 2, ("r", 1): 2, ("f", 1): 1}), set(MODELS))
        for inverse in (False, True):
            loop = Graph(range(2), [(0, 0), (0, 1)])
            self.assertEqual(complete(loop, [(0, 0)], {("f", 0): 1}, inverse=inverse), set(MODELS))
            cycle = Graph(range(2), [(0, 1), (1, 0)])
            prefix = {("f", 0): 1}
            self.assertFalse(complete(cycle, [(0, 0)], prefix, inverse=inverse))
            prefix["r", 0] = 1
            self.assertEqual(complete(cycle, [(0, 0)], prefix, inverse=inverse), set(MODELS))

    def test_free_domain_cases_and_unearned_negative(self):
        graph = Graph(range(2), [(0, 1)])
        self.assertEqual(complete(graph, [(0, 0), (2, 2), (0, 0)], {}, plus=False), set(MODELS))
        absent = Graph(range(2), [], predicate_known=False)
        self.assertEqual(complete(absent, [(0, 0), (1, 2)], {}), set(MODELS))
        # (1,2) would close (0,2). It has no paid exhaustion.
        rows = [(0, 2), (1, 2)]
        self.assertFalse(complete(graph, rows, {("f", 0): 2}))
        self.assertEqual(complete(graph, rows, {("f", 0): 2, ("f", 1): 1}), set(MODELS))
