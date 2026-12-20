"""Physical collisions, commitments and tight examples for mixed SCC prices."""
import unittest

from ..oracle.graph import Graph
from .report import RESULTS, lines
from .sink_checks import wheel
from .sink_price import priced
from .sink_price_checks import check, joint_lower, shared_sink
from .sink_price_dispatch import report


class MixedSink(unittest.TestCase):
    def test_independent_meeting_sums_and_unused_deposits(self):
        rows = lines(RESULTS / "sink" / "prices.jsonl")
        totals = report(rows)
        self.assertEqual(totals["w1"][1]["items"], 70714)
        self.assertEqual(totals["w4"][3]["credit"], 914288)
        self.assertEqual(totals["w4"][3]["unread_credit"], 3827)
        for w, v in totals.items():
            for x in v:
                self.assertLessEqual(x["stronger"], x["ceiling"])
                self.assertLessEqual(x["paid"], x["credit"])
        rows[-1]["predictions"]["w1"][-1]["credit"] += 1
        with self.assertRaises(ValueError):
            report(rows)

    def test_distinct_postings_can_replace_duplicate_prefix_bills(self):
        graph, rows = shared_sink()
        curve = check(graph, rows, True, False, 1)
        for c in curve:
            a, b = c["alpha"], c["beta"]
            self.assertEqual(c["optimum"], a*7+b*14)
            self.assertEqual(joint_lower(curve[:-1], 2, a, b), c["joint"])

    def test_discount_a_collision_once(self):
        graph, rows = shared_sink()
        for a, b, events, items, dual, discount, unread, private in (
            (0, 1, 22, 15, 8, 0, 0, 0), (1, 0, 19, 12, 5, 1, 0, 0),
            (1, 1, 20, 13, 13, 1, 1, 0), (4, 1, 19, 12, 28, 4, 3, 0),
            (2, 3, 20, 13, 34, 2, 2, 2),
        ):
            for inverse in (False, True):
                order = [(t, s) for s, t in rows] if inverse else rows
                c, answers = priced(graph, order, True, inverse, 1, a, b)
                self.assertFalse(any(answers.values()))
                self.assertGreater(c["same_key"], 0)
                self.assertEqual((c["events"], c["items"], c["dual"]), (events, items, dual))
                self.assertEqual((c["discount"], c["unread_credit"], c["unused_private"]),
                                 (discount, unread, private))

    def test_hidden_winner_has_no_posting_discount(self):
        for k in (2, 4, 8):
            g, rows = wheel(k, k*k, k//2)
            for a, b in ((0, 1), (1, 0), (4, 1), (2, 3)):
                c, answers = priced(g, rows, True, False, 1, a, b)
                self.assertTrue(all(answers.values()))
                self.assertEqual((c["discount"], c["same_key"]), (0, 0))
                self.assertEqual(c["dual"], (a+b)*(k*k+k-1))
                self.assertEqual(c["paid"], (a+b)*(2*k+(k+1)*(k*k-1)))

    def test_free_and_invalid_prices(self):
        g = Graph([0], [], False)
        for a, b in ((0, 1), (1, 0), (1, 1)):
            c, answers = priced(g, [(0, 0), (1, 0)], False, False, 4, a, b)
            self.assertEqual((c["paid"], c["dual"], sum(answers.values())), (0, 0, 1))
        for a, b in ((0, 0), (-1, 1), (True, 1), (2, .5)):
            with self.assertRaises(ValueError):
                priced(g, [], True, False, 1, a, b)
