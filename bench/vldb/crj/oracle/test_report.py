import json
from pathlib import Path
import tempfile
import unittest

from .__main__ import report
from .graph import Graph
from .replay import simulate


class TraceReports(unittest.TestCase):
    def test_manifest_selects_known_and_absent_predicates(self):
        nodes = [1000001, 1000002]
        edge = [tuple(nodes)]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            graph, traces, manifest = (root / name for name in ("graph", "traces", "manifest"))
            graph.write_text(json.dumps(dict(nodes=nodes, edges=edge)))
            batch = dict(eligible=True, plus=True, inverse=False, pairs=1, sources=1, targets=1)
            manifest.write_text(json.dumps(dict(cases=[
                dict(batch, predicate_known=True), dict(eligible=False), dict(batch, predicate_known=False)
            ])))
            known = simulate(Graph(nodes, edge), edge, True, False, "paired")
            absent = simulate(Graph(nodes, [], False), edge, True, False, "paired")
            traces.write_text(json.dumps(known) + "\n" + json.dumps(absent) + "\n")
            result = report(graph, traces, "replay", manifest)
            self.assertEqual(result["verified"], 2)
            self.assertEqual([m["ratio"] for m in result["metrics"]], ["2", None])
            self.assertEqual([m["matches"] for m in result["metrics"]], [1, 0])
            self.assertNotIn("1000001", json.dumps(result))
            self.assertNotIn(tmp, json.dumps(result))
            traces.write_text(json.dumps(known))
            with self.assertRaisesRegex(ValueError, "missing trace"):
                report(graph, traces, "replay", manifest)
            traces.write_text(json.dumps(absent))
            with self.assertRaisesRegex(ValueError, "flags disagree"):
                report(graph, traces, "replay", manifest)

    def test_skips_are_counted_and_not_top_coded(self):
        with tempfile.TemporaryDirectory() as tmp:
            graph, batches = (Path(tmp) / name for name in ("graph", "batches"))
            graph.write_text('{"nodes": [], "edges": []}')
            batch = dict(plus=True, inverse=False, pairs=[[i, 1] for i in range(4097)])
            batches.write_text(json.dumps(batch))
            result = report(graph, batches, "simulate")
            self.assertEqual(result["verified"], 0)
            self.assertEqual(result["metrics"], [])
            self.assertEqual(result["skipped"], [{"batch": 0, "reason": "distinct_pairs"}])
