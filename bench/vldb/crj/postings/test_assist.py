"""Pacing, independent exact costs, and auxiliary-only roots."""
import unittest

from ..oracle.graph import Graph, LimitExceeded, offline
from .assist_checks import carry, cover, sharp
from .guards import exact
from .relay import INTERVALS, run
from .relay_cases import tight


class Assistance(unittest.TestCase):
    def test_both_finite_bounds_are_sharp(self):
        for mode, d in INTERVALS.items():
            self.assertEqual(sharp(7, mode)["events"], 14*(d+1)+2)
            g, rows = tight(7, d)
            ans = exact(g, rows, True, False, guard="none", relay="first", meeting=True)
            self.assertEqual(ans.cost, 8)
            (s, t), = rows
            if d > 1:  # For d=1 the direct route ties.
                self.assertEqual(ans.lengths["f", g.forward[s][0]], 7)
            self.assertEqual(ans.lengths["r", t], 0)
            inverse, _ = run(g, [(t, s)], True, True, mode)
            inverse.check(d, ans.direct, ans.cost)
            self.assertEqual(inverse.events, 14*(d+1)+2)
            with self.assertRaises(LimitExceeded):
                run(g, rows, True, False, mode, limit=inverse.events-1)

    def test_credit_crosses_pivots(self):
        self.assertEqual(carry(16, "assist-half")["carried"], 113)
        self.assertEqual(carry(16, "assist-quarter")["carried"], 177)

    def test_first_excludes_the_seed_and_keeps_nonempty_returns(self):
        graph = Graph(range(5), [(0, 0), (0, 1), (1, 2), (2, 0), (3, 1)])
        rows = [(0, 0), (0, 2), (0, 2), (3, 0), (1, 0), (2, 2), (4, 4), (5, 5)]
        for inverse in (True, False):
            for plus in (True, False):
                truth = offline(graph, rows, plus, inverse).decisions
                for mode, d in INTERVALS.items():
                    plan = exact(graph, rows, plus, inverse, meeting=not mode.endswith("-paired"),
                                 guard="none", relay="first")
                    c, seen = run(graph, rows, plus, inverse, mode)
                    c.check(d, plan.direct, plan.cost)
                    self.assertEqual(seen, truth)
                    self.assertLessEqual(plan.cost, c.events)

    def test_all_free_and_unopened_roots(self):
        graph = Graph([0], [], False)
        rows = [(0, 0), (1, 1), (1, 0)]
        for mode, interval in INTERVALS.items():
            c, seen = run(graph, rows, False, True, mode)
            c.check(interval, 0, 0)
            self.assertEqual(list(seen.values()), [True, False, False])
            self.assertEqual(c.events, 0)
        with self.assertRaises(ValueError):
            run(graph, rows, False, True, "typo")

    def test_vertex_cover_with_and_without_meetings(self):
        cycle = [(0, 1), (1, 2), (0, 2)]
        for meeting in (False, True):
            self.assertFalse(cover(3, cycle, 1, meeting)["cover"])
            self.assertTrue(cover(3, cycle, 2, meeting)["cover"])
