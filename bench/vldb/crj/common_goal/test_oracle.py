import io
import json
import sys
import unittest
from unittest.mock import patch

from . import evaluate
from .__main__ import main
from .exhaustive import verify
from .oracle import prepare
from .reference import optimum
from .sweep import Prefix


class CommonGoalTests(unittest.TestCase):
    def test_read_one_batch(self):
        data = '{"edges": [[0,1],[1,2]], "pairs": [[0,2],[0,2]], "meeting": true}'
        out = io.StringIO()
        with patch.object(sys, "argv", ["common_goal", "--stdin"]), \
                patch.object(sys, "stdin", io.StringIO(data)), patch.object(sys, "stdout", out):
            main()
        report = json.loads(out.getvalue())
        self.assertEqual(report["accepted"], [True, True])
        self.assertEqual(report["prices"]["fixed"], dict(events=2, opposite=1, solo=3))
        self.assertEqual(report["paired"]["events"], 2)

    def test_all_two_vertex_graphs(self):
        counts = verify(2)
        self.assertEqual(counts["graphs"], 16)
        self.assertEqual(counts["batches"], 256)
        self.assertEqual(counts["serial_checks"], 512)
        self.assertEqual(counts["interleaved_checks"], 384)
        self.assertEqual(counts["funded_charged_losses"], 1)

    def test_bound_variables_and_one_goal_required(self):
        for pairs in ([], [(0, 1), (1, 2)], [(False, 1)], [(1, -1)]):
            with self.assertRaises(ValueError):
                evaluate([], pairs)
        for override in (dict(meeting=1), dict(plus=None), dict(predicate_known=False)):
            with self.assertRaises(ValueError):
                evaluate([(1, 2)], [(1, 2)], **override)

    def test_zero_work_and_nonempty_return(self):
        rows = [(4, 4), (2, 4), (4, 4)]
        absent = evaluate([], rows, plus=False, domain=[4], predicate_known=False)
        self.assertEqual(absent.accepted, (True, False, True))
        self.assertEqual(absent.paired.events, 0)
        self.assertEqual(absent.prices.distinct, Prefix(0, 0, 0))
        inactive = evaluate([], [(4, 4)], plus=False)
        self.assertEqual(inactive.accepted, (False,))
        failed = evaluate([], [(4, 4)], meeting=True)
        self.assertEqual(failed.accepted, (False,))
        self.assertEqual((failed.paired.events, failed.paired.publications), (2, 0))

        cycle = [(1, 2), (2, 1)]
        direct = evaluate(cycle, [(1, 1)])
        meet = evaluate(cycle, [(1, 1)], meeting=True)
        self.assertEqual(direct.accepted, (True,))
        self.assertEqual(direct.prices.fixed, Prefix(3, 0, 3))
        self.assertEqual((direct.paired.events, meet.paired.events), (6, 2))

    def test_opposite_can_settle_a_future_duplicate(self):
        result = evaluate([(8, 9), (8, 9)], [(1, 9), (8, 9), (1, 9), (8, 9)])
        self.assertEqual(result.accepted, (False, True, False, True))
        self.assertEqual((result.paired.events, result.paired.edges), (2, 1))
        self.assertEqual(result.paired.publications, 1)

    def test_paid_verdict_precedes_free_skips(self):
        rows = [(1, 9), (2, 9)]
        early = evaluate([(2, 1), (8, 9)], rows).paired
        longer = evaluate([(2, 1), (8, 9), (7, 9)], rows).paired
        self.assertEqual((early.events, early.publications, early.skips), (6, 1, 0))
        self.assertEqual((longer.events, longer.publications, longer.skips), (6, 2, 1))
        # Same-step exhaustion can publish. A future covered root is then
        # already settled by the opposite traversal, with no selected skip.
        simultaneous = evaluate([(1, 2), (8, 9)], rows).paired
        self.assertEqual((simultaneous.events, simultaneous.covered, simultaneous.skips), (6, 2, 0))
        isolated = evaluate([(1, 2)], rows).balanced
        self.assertEqual((isolated.events, isolated.covered), (2, 0))

    def test_later_opposite_arrival_hits_an_earlier_selected_vertex(self):
        edges = [(2, 1), (1, 3), (0, 3)] + [(2, x) for x in range(4, 8)]
        edges += [(x, 3) for x in range(8, 12)]
        direct = evaluate(edges, [(2, 3)])
        meet = evaluate(edges, [(2, 3)], meeting=True)
        self.assertEqual(direct.prices.fixed, Prefix(7, 0, 7))
        self.assertEqual(meet.prices.fixed, Prefix(3, 2, 7))
        self.assertEqual((direct.paired.events, meet.paired.events), (14, 4))

    def test_late_publisher_breaks_a_reordered_factor_two(self):
        # Each winner first pays both leaves of 0. Put the successful
        # predecessor 33 beyond the complete fixed-order opposite budget.
        edges = [(0, 2), (0, 3), (1, 33), (33, 34)]
        edges += [(x, y) for x in (4, 5) for y in (0, 1)]
        edges += [(x, 34) for x in range(6, 33)]
        for meeting in (False, True):
            late = evaluate(edges, [(4, 34), (5, 34), (0, 34)], meeting=meeting)
            early = evaluate(edges, [(0, 34), (4, 34), (5, 34)], meeting=meeting)
            self.assertEqual(late.prices.closure_events, 5)
            self.assertEqual(late.prices.fixed.events, 27)
            self.assertEqual(late.prices.reordered, early.prices.fixed)
            self.assertEqual(late.prices.reordered.events, 17)
            self.assertEqual(late.prices.distinct, Prefix(14, 0, 14))
            self.assertEqual(late.paired.events, 54)
            self.assertGreater(late.paired.events, 2 * late.prices.reordered.events)

    def test_repeated_winners_pay_more_for_fewer_distinct_cells(self):
        # Twenty decoys precede hub 20 in the goal posting. Distinct
        # funding stops exactly one delivery before discovering that hub.
        edges = [(x, 32) for x in range(20)] + [(20, y) for y in range(21, 33)]
        edges += [(x, 20) for x in range(33, 37)]
        result = evaluate(edges, [(x, 32) for x in range(33, 37)], meeting=True)
        self.assertEqual(result.prices.fixed, Prefix(25, 21, 56))
        self.assertEqual(result.prices.distinct, Prefix(20, 0, 20))
        self.assertEqual((result.funded.events, result.paired.events), (76, 46))
        self.assertEqual((result.funded.distinct, result.balanced.distinct), (40, 40))
        self.assertEqual((result.balanced.selected, result.balanced.opposite), (42, 21))

    def test_orientation_and_interleaved_optimum(self):
        edges = [(1, 2), (1, 4), (2, 3), (4, 9), (6, 2), (6, 4)]
        pairs = [(1, 9), (6, 9), (2, 9), (1, 9)]
        batch = prepare(edges, pairs)
        for meeting in (False, True):
            result = evaluate(edges, pairs, meeting=meeting)
            self.assertEqual(optimum(batch, meeting, interleave=True),
                             (result.prices.reordered, result.prices.distinct))
            for reverse in (False, True):
                for inverse in (False, True):
                    graph = [(y, x) for x, y in edges] if reverse != inverse else edges
                    rows = [(y, x) for x, y in pairs] if reverse else pairs
                    self.assertEqual(evaluate(graph, rows, meeting=meeting, reverse=reverse,
                                              inverse=inverse), result)
