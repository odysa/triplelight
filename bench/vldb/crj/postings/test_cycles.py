"""Operational cycle choices have distinct prices despite identical signs."""
import unittest

from ..oracle.graph import Graph, LimitExceeded
from .cycle_checks import check, hidden_exit
from .cycles import RULES, simulate
from .sign_checks import both_axes, common, ring


class DynamicSigns(unittest.TestCase):
    def test_two_anchor_groups_and_duplicate_rows(self):
        g, rows = common(5, 2)
        expected = dict.fromkeys(rows, False)
        for inverse in (False, True):
            pairs = [(v, u) for u, v in rows] if inverse else rows
            for rule, events in (("transfer", 180), ("descent", 60), ("both", 60),
                                 ("reserve", 74), ("anchor", 130)):
                c, ans = simulate(g, pairs*2, True, inverse, 4, rule)
                self.assertEqual(ans, dict.fromkeys(pairs, False) if inverse else expected)
                self.assertEqual(c["events"], events)
                self.assertEqual(c["unions"], 0 if rule == "descent" else 5)
                if rule == "reserve":
                    self.assertEqual((c["anchors"], c["max_streak"]), (7, 3))
                if rule == "both":
                    self.assertEqual((c["descent_groups"], c["descent_no"], c["transfer_no"]), (5, 5, 5))

    def test_two_axis_exclusion_and_incomplete_demands(self):
        g, rows = both_axes()
        c, _ = simulate(g, rows, True, False, 1, "descent")
        self.assertEqual((c["events"], c["descent_no"]), (12, 3))
        for rule in RULES:
            c, _ = simulate(g, rows[:-1], True, False, 1, rule)
            self.assertEqual(c["descent_groups"], 0)

    def test_expensive_representative_and_shallow_exit(self):
        for m in (3, 16, 80):
            g, rows = hidden_exit(m)
            for width in (1, 4):
                for rule in RULES:
                    c, answers = simulate(g, rows, True, False, width, rule)
                    self.assertEqual(answers, dict.fromkeys(rows, True))
                    self.assertEqual(c["events"], 2*(m+1) if rule == "anchor" else 7)
                    self.assertEqual(c["descent_groups"], 0)
                    self.assertEqual(c["transfer_yes"], int(rule != "descent"))
        c, _ = check(*hidden_exit(3), True, False, 4)
        self.assertEqual(c["reserve"]["full_rounds"], 3)

    def test_no_unsupported_early_signs_or_silent_limits(self):
        graph = Graph(range(4), [(0, 1), (1, 0), (0, 3), (3, 2)])
        for rule in RULES:
            _, answers = simulate(graph, [(0, 2), (1, 2)], True, False, 1, rule)
            self.assertEqual(answers, {(0, 2): True, (1, 2): True})
            with self.assertRaises(LimitExceeded):
                simulate(*ring(2, 2), True, False, 1, rule, limit=5)
