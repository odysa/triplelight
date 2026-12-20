"""Replay checks for final coverage of cells omitted by a product operator."""
import copy
from itertools import product
import json
from pathlib import Path
import random
import tempfile
import unittest

from .__main__ import report
from .factor_trace import assess_factor
from .graph import Graph
from .replay import simulate
from .test_replay import transitive


class ProductTraceTests(unittest.TestCase):
    def test_billion_implicit_occurrence_pairs_from_matching_pivots(self):
        n = 4096
        left, right = list(range(1, n + 1)), list(range(n + 1, 2 * n + 1))
        graph = Graph(range(2 * n + 1), [(s, 0) for s in left] + [(0, t) for t in right])
        trace = simulate(graph, zip(left, right), True, False, "hub", endpoints=set(left + right))
        fixture = dict(source_ids=left, target_ids=right, source_weights=[8] * n,
                       target_weights=[8] * n, count=1 << 30)
        metrics = assess_factor(graph, trace, fixture, 0)
        self.assertEqual((metrics["pivots"], metrics["demands"], metrics["matches"]), (n, n * n, 1 << 30))
        self.assertEqual(metrics["work"], metrics["opt"])

    def test_implicit_cells_require_proof_and_exterior_is_fixed(self):
        graph = Graph(range(5), [(1, 0), (2, 0), (0, 3), (0, 4)])
        fixture = dict(source_ids=[1, 2], target_ids=[3, 4],
                       source_weights=[2, 3], target_weights=[4, 5], count=45)
        trace = simulate(graph, [(1, 3), (1, 4), (2, 3)], True, False, "hub", endpoints={1, 2, 3, 4})
        metrics = assess_factor(graph, trace, fixture, 0)
        self.assertEqual((metrics["pivots"], metrics["demands"], metrics["matches"]), (3, 4, 45))
        self.assertEqual((metrics["opt"], metrics["work"]), (4, 6))
        partial = simulate(graph, [(1, 3), (1, 4)], True, False, "hub", endpoints={1, 2, 3, 4})
        with self.assertRaisesRegex(ValueError, "incomplete"):
            assess_factor(graph, partial, fixture, 0)
        # ID 0 is now an implicit endpoint. It cannot serve as a label.
        with self.assertRaisesRegex(ValueError, "mismatch"):
            assess_factor(graph, trace, dict(source_ids=[1, 2, 0], target_ids=[3, 4]), 0)
        with self.assertRaisesRegex(ValueError, "count"):
            assess_factor(graph, trace, dict(fixture, count=44), 0)
        with self.assertRaisesRegex(ValueError, "weight"):
            assess_factor(graph, trace, dict(fixture, source_weights=[5]), 0)
        with self.assertRaisesRegex(ValueError, "duplicate"):
            assess_factor(graph, trace, dict(fixture, source_ids=[1, 1]), 0)
        with self.assertRaisesRegex(ValueError, "pivot"):
            assess_factor(graph, trace, dict(fixture, source_ids=[0, 1]), 0)
        forged = copy.deepcopy(trace)
        forged["decisions"][0][3] = "meet"
        with self.assertRaisesRegex(ValueError, "decisions"):
            assess_factor(graph, forged, fixture, 0)

    def test_complete_weighted_replay(self):
        rng = random.Random(21280)
        left, right = [1, 2, 3, 7], [2, 3, 4, 7]
        keys = list(product(left, right))
        for seed in range(128):
            known = bool(seed % 9)
            edges = [e for e in product(range(7), repeat=2) if known and rng.randrange(5) == 0]
            graph = Graph(range(7), edges, known)
            closure = transitive(graph.nodes, edges)
            plus, inverse = bool(seed & 1), bool(seed & 2)
            rng.shuffle(keys)
            fixture = dict(source_ids=left, target_ids=right, source_weights=left, target_weights=right,
                           count=sum(s * t for s, t in keys if ((t, s) if inverse else (s, t)) in closure
                                     or (not plus and s == t and s in graph.nodes)))
            for mode in ("paired", "hub"):
                trace = simulate(graph, keys, plus, inverse, mode, endpoints=set(left + right))
                self.assertEqual(assess_factor(graph, trace, fixture, 0)["matches"], fixture["count"])

    def test_sibling_file_coverage_and_privacy(self):
        with tempfile.TemporaryDirectory() as tmp:
            graph, trace, factors = (Path(tmp) / name for name in ("graph", "trace", "factors"))
            nodes = [12341234, 82342345]
            graph.write_text(json.dumps(dict(nodes=nodes, edges=[])))
            fixture = json.dumps(dict(source_ids=nodes, target_ids=nodes, count=2))
            factors.write_text(fixture)
            # Two empty probes in each role suffice, the free diagonals are implicit.
            line = simulate(Graph(nodes, []), [(nodes[0], nodes[1]), (nodes[1], nodes[0])], False, False,
                            "paired")
            trace.write_text(json.dumps(line))
            result = report(graph, trace, "replay", factors=factors)
            self.assertEqual(result["verified"], 1)
            self.assertNotIn(str(nodes[0]), json.dumps(result))
            self.assertEqual(len(result["factors_sha256"]), 64)
            factors.write_text(fixture + "\n" + fixture)
            with self.assertRaisesRegex(ValueError, "missing factor trace"):
                report(graph, trace, "replay", factors=factors)
            factors.write_text("")
            with self.assertRaisesRegex(ValueError, "missing factor fixture"):
                report(graph, trace, "replay", factors=factors)
