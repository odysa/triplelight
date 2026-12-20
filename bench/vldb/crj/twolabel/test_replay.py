"""Reject partial and forged products, including overlaps between labels."""

import copy
from itertools import product
import json
from pathlib import Path
import random
import tempfile
import unittest

from ..oracle.graph import Graph, LimitExceeded
from ..oracle.replay import simulate as simulate_one
from ..oracle.test_replay import transitive
from .__main__ import report
from .comparator import optimum
from .replay import assess, simulate
from .test_product import decoys


class ReplayTests(unittest.TestCase):
    def test_two_shared_labels_and_direct_arrival_count_once(self):
        graph = Graph(range(10), [(3, 0), (3, 1), (3, 5), (0, 5), (1, 5),
                                  (4, 8), (4, 9), (2, 6), (7, 6)])
        fixture = dict(source_ids=[3, 4], target_ids=[6, 5], source_weights=[7, 11],
                       target_weights=[3, 5], count=35)
        trace = simulate(graph, [(3, 6), (4, 5), (4, 6)], True, False, "two", {3, 4, 5, 6})
        self.assertEqual(assess(graph, trace, fixture, 0, matching=True)["matches"], 35)
        with self.assertRaisesRegex(ValueError, "weighted count"):
            assess(graph, trace, dict(fixture, count=70), 0)

    def test_complete_and_partial_matching(self):
        for k, policy in [(1, "hub"), (2, "two")]:
            graph, left, right = decoys(21, k, 7)
            fixture = dict(source_ids=list(left), target_ids=list(right), count=441)
            warm = list(zip(left, right))
            endpoints = left.keys() | right.keys()
            trace = simulate(graph, warm, True, False, policy, endpoints)
            metrics = assess(graph, trace, fixture, 0, matching=True)
            self.assertEqual((metrics["work"], metrics["opt"]), (42 * k, 42 * k))
            self.assertTrue(metrics["matching_certificate"])
            self.assertEqual(metrics["ratio"], "1")
            if k == 1:
                self.assertEqual(trace, simulate_one(graph, warm, True, False, "hub", endpoints=endpoints))
            partial = simulate(graph, warm[:-1], True, False, policy, endpoints)
            with self.assertRaisesRegex(ValueError, "incomplete certificates"):
                assess(graph, partial, fixture, 0)
            with self.assertRaisesRegex(ValueError, "missing matching"):
                assess(graph, partial, fixture, 0, matching=True)
            for field in ("events", "decisions", "pairs"):
                bad = copy.deepcopy(trace)
                bad[field].pop()
                with self.assertRaisesRegex(ValueError, "trace mismatch"):
                    assess(graph, bad, fixture, 0)

    def test_independent_coverage(self):
        rng = random.Random(314)
        for _ in range(256):
            vertices = range(12)
            edges = [e for e in product(vertices, repeat=2) if rng.randrange(7) == 0]
            graph = Graph(vertices, edges)
            closure = transitive(vertices, edges)
            plus, inverse = bool(rng.getrandbits(1)), bool(rng.getrandbits(1))
            left, right = [0, 1, 2, 3, 12], [2, 3, 4, 5, 12]
            expected = sum(((t, s) if inverse else (s, t)) in closure
                           or (not plus and s == t and s in vertices)
                           for s in left for t in right)
            fixture = dict(source_ids=left, target_ids=right, count=expected)
            pivots = list(product(left, right))
            rng.shuffle(pivots)
            trace = simulate(graph, pivots, plus, inverse, "two", set(left + right))
            metrics = assess(graph, trace, fixture, 0)
            self.assertEqual(metrics["matches"], expected)
            self.assertEqual(metrics["opt"], optimum(
                graph, dict.fromkeys(left, 1), dict.fromkeys(right, 1), plus, inverse, 2))

    def test_matching_shortcut_agrees_with_exact_cost_on_every_three_node_graph(self):
        arcs = list(product(range(3), repeat=2))
        fixture = dict(source_ids=[0, 1], target_ids=[1, 0])
        pivots = [(0, 1), (1, 0), (0, 0), (1, 1)]
        for mask in range(512):
            graph = Graph(range(3), [e for i, e in enumerate(arcs) if mask >> i & 1])
            for plus in (False, True):
                trace = simulate(graph, pivots, plus, False, "two", {0, 1})
                metrics = assess(graph, trace, fixture, 0, matching=True)
                exact = optimum(graph, {0: 1, 1: 1}, {1: 1, 0: 1}, plus, False, 2)
                self.assertEqual(metrics["opt"], exact)

    def test_absent_link_and_off_graph_identity(self):
        graph = Graph([1, 2], [], predicate_known=False)
        fixture = dict(source_ids=[1, 3], target_ids=[3, 1], count=1)
        trace = simulate(graph, [], False, True, "two", {1, 3})
        self.assertEqual(assess(graph, trace, fixture, 0)["opt"], 0)
        self.assertIsNone(assess(graph, trace, fixture, 0)["ratio"])

    def test_tight_matching_without_a_dead_end_prefix_or_dense_cut(self):
        # Both early neighbors continue along irrelevant edges. No formula
        # for dead ends applies. The matching alone certifies optimality.
        size = 257
        left = list(range(5, 5 + size))
        right = list(range(5 + size, 5 + 2 * size))
        edges = [(0, 3), (4, 1)] + list(product(left, [0, 2])) + list(product([1, 2], right))
        graph = Graph(range(5 + 2 * size), edges)
        fixture = dict(source_ids=left, target_ids=right, count=size ** 2)
        with self.assertRaises(LimitExceeded):
            optimum(graph, dict.fromkeys(left, 1), dict.fromkeys(right, 1), True, False, 2)
        trace = simulate(graph, list(zip(left, right)), True, False, "two", set(left + right))
        metrics = assess(graph, trace, fixture, 0, matching=True)
        self.assertTrue(metrics["matching_certificate"])
        self.assertEqual((metrics["work"], metrics["opt"]), (4 * size, 4 * size))

    def test_cheaper_asymmetric_meeting_requires_full_cut(self):
        graph = Graph(range(7), [(5, 2), (5, 3), (1, 6), (2, 6), (4, 6)])
        fixture = dict(source_ids=[5], target_ids=[6], count=1)
        trace = simulate(graph, [(5, 6)], True, False, "two", {5, 6})
        metrics = assess(graph, trace, fixture, 0, matching=True)
        self.assertNotIn("matching_certificate", metrics)
        self.assertEqual((metrics["work"], metrics["opt"]), (4, 3))

    def test_skip_exact_cut_but_verify_trace(self):
        size = 257
        left = list(range(size))
        right = list(range(size, 2 * size))
        graph = Graph(left + right, [])
        fixture = dict(source_ids=left, target_ids=right, count=0)
        trace = simulate(graph, list(zip(left, right)), True, False, "two", graph.nodes)
        metrics = assess(graph, trace, fixture, 0)
        self.assertEqual(metrics["oracle_skip"], "offline_cells")
        self.assertIsNone(metrics["opt"])
        self.assertIsNone(metrics["ratio"])

    def test_strict_sidecar_and_types(self):
        trace = dict(v=1, strategy="two", plus=True, inverse=False, predicate_known=True,
                     pairs=[[0, 3]], zero=[],
                     events=[[1, 0, 3, "f", 0, 1, 2, False], [1, 0, 3, "r", 3, 1, 2, False]],
                     decisions=[[1, 0, 3, "hub", True]])
        fixture = dict(source_ids=[0], target_ids=[3], count=1)
        graph = Graph(range(4), [[0, 2], [2, 3]])
        for bad in (dict(fixture, source_weights=[True]), dict(fixture, count=True),
                    dict(fixture, source_ids=[0, 0]), dict(fixture, target_ids=[1])):
            with self.assertRaises(ValueError):
                assess(graph, trace, bad, 0)
        with tempfile.TemporaryDirectory() as tmp:
            g, data, factors = [Path(tmp) / name for name in ("graph", "trace", "factor")]
            g.write_text(json.dumps(dict(nodes=list(range(4)), edges=[[0, 2], [2, 3]])))
            data.write_text(json.dumps(trace))
            factors.write_text(json.dumps(fixture))
            self.assertEqual(report(g, data, factors)["oracle_verified"], 1)
            factors.write_text("\n".join([json.dumps(fixture)] * 2))
            with self.assertRaisesRegex(ValueError, "one factor record"):
                report(g, data, factors)
        trace["events"][0][-1] = 0
        with self.assertRaisesRegex(ValueError, "trace mismatch"):
            assess(graph, trace, fixture, 0)


if __name__ == "__main__":
    unittest.main()
