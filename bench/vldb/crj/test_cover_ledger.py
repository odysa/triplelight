"""Tripwires for the minimum-root comparison and its private trace alignment."""
import unittest

from cover_ledger import matching, roles
from cover_traces import aligned
from families import Batch
from oracle.cover import run
from oracle.cut import minimum
from oracle.graph import Graph, offline
from oracle.replay import simulate


class CoverControls(unittest.TestCase):
    def test_dense_separation_against_the_exact_prefix_oracle(self):
        for n in (2, 3, 4, 8, 16):
            arcs = [(i, j) for i in range(n) for j in range(n) if i != j] + [(n, n)]
            graph = Graph(range(n + 1), arcs)
            rows = [(i, j) for i in range(n) for j in (i, n)]
            model = offline(graph, rows, True, False)
            self.assertEqual(minimum(model.meeting).cost, 2 * n + 2)
            self.assertEqual(len(simulate(graph, rows, True, False, "meeting")["events"]), 2 * n + 4)
            for reverse in (False, True):
                answers, roots, events = run(graph, rows, True, False, reverse)
                self.assertEqual(answers, model.decisions)
                self.assertEqual((roots, events), (n, n ** 3))

    def test_free_pairs_are_absent_from_the_demand_graph(self):
        query = Batch("duplicate", 2, [(1, 1), (2, 3), (2, 3)], plus=False)
        plan = roles(query)
        self.assertEqual(plan, ({"cover": (1, 0), "cover-reverse": (0, 1), "matched": (1, 1)}, 1))
        case = dict(rows=3, pairs=2, sources=2, targets=2, plus=False, inverse=False, predicate_known=True)
        valid = dict(case, strategy="cover", matched_pairs=1, matching_probes=2, matching_passes=2,
                     matching_ns=1, opened_forward=1, opened_reverse=0, scheduler_ns=2, peak_bytes=500,
                     events=1, seeks=1, rounds=1, edges=0, input_bytes=100, scratch_bytes=400)
        matching(valid, case, plan)
        for key, value in (("opened_reverse", 1), ("matched_pairs", 2), ("seeks", 2), ("matching_ns", 3),
                           ("matching_passes", 3), ("matching_probes", 0), ("peak_bytes", 501)):
            with self.assertRaises(ValueError, msg=key):
                matching(dict(valid, **{key: value}), case, plan)

    def test_one_mapping_must_explain_all_duplicate_terms_in_order(self):
        source = dict(plus=True, inverse=False, pairs=[[1, 2], [1, 3], [1, 2]])
        trace = dict(source, pairs=[[4, 5], [4, 6]])
        self.assertEqual(aligned(source, trace)["pairs"], [[4, 5], [4, 6], [4, 5]])
        for pairs in ([[4, 5], [9, 6]], [[4, 5], [4, 5]], [[4, 5]], [[4, 5], [4, 6], [4, 5]]):
            with self.assertRaises(ValueError):
                aligned(source, dict(trace, pairs=pairs))
