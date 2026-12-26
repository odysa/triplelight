"""Graph-free checks for the original anchored pair transport and roster."""

from base64 import b64encode
from collections import Counter
from contextlib import nullcontext
from io import BytesIO
from itertools import product
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from bench.vldb.wdbench import hdt_pairs as pairs


def cell(tag, *parts):
    return tag + b"," + b",".join(b64encode(value.encode()) for value in parts)


def frame(x, y):
    return x + b" " + y + b"\n"


def sample(key, raw):
    n = raw.count(b"\n") if raw != b"\n" else 0
    return dict(case=key, start=1, wall_ns=1, hdt_ns=1, hdt_rows=n, wire_bytes=len(raw), **pairs.decode(raw, n))


def controls(plan):
    return [dict(case=k, status="ok", start=1, wall_ns=1, hdt_ns=1, hdt_rows=bag[0], typed=bag,
                 wire_bytes=1, json_bytes=128) for k, bag in plan["controls"].items()]


class PairProof(unittest.TestCase):
    def setUp(self):
        self.plan = pairs.parse(pairs.PLAN.read_bytes())
        self.uri = cell(b"U", "urn:root")
        self.blank = cell(b"B", "private")
        self.a = frame(self.uri, self.blank)
        self.b = frame(self.uri, cell(b"B", "different"))
        self.fixed = frame(self.uri, cell(b"L", "café", "fr", ""))

    def test_multiplicity_cross_check(self):
        # Enumerate hidden witnesses independently of the grouped count under test.
        relations = list(product((0, 1), repeat=4))
        edges = list(product(range(2), repeat=2))
        for prefix, output, closure in product(relations, relations, [{0}, {0, 1}, set()]):
            q = [edge for edge, included in zip(edges, prefix) if included]
            p = [edge for edge, included in zip(edges, output) if included]
            explicit = Counter((s, o) for s, o in p for x, z in q if s == x and z in closure)
            counts = Counter(x for x, z in q if z in closure)
            self.assertEqual(Counter({(s, o): counts[s] for s, o in p}), explicit)

    def test_intersection_uses_positive_paths_and_boolean_endpoints(self):
        def positive(anchor, edges):
            reached = set()
            frontier = {anchor}
            while frontier:
                frontier = {y for x, y in edges if x in frontier} - reached
                reached.update(frontier)
            return reached

        links = {(0, 1), (0, 2), (1, 3), (2, 3), (4, 3)}
        left = positive(0, links)
        right = positive(4, links)
        self.assertNotIn(0, left)
        self.assertEqual(left & right, {3})
        self.assertIn(0, positive(0, links | {(3, 0)}))

    def test_frame_does_not_flatten_blank_groups_or_duplicates(self):
        shared = pairs.decode(2 * self.a + self.fixed, 3)
        renamed = pairs.decode(self.fixed + 2 * self.b, 3)
        self.assertEqual(shared["typed"], renamed["typed"])
        self.assertNotEqual(shared["typed"], pairs.decode(self.a + self.b + self.fixed, 3)["typed"])
        self.assertNotEqual(shared["typed"], pairs.decode(self.a + self.fixed, 2)["typed"])
        self.assertEqual(pairs.decode(b"\n", 0)["typed"], self.plan["controls"]["c2rpqs/416"])
        linked = frame(self.blank, cell(b"B", "second"))
        self.assertEqual(pairs.decode(linked, 1)["status"], "unsupported_bnode")

    def test_incomplete_frames(self):
        for raw, n in ((self.a, 0), (self.a, 2), (self.a.rstrip(), 1), (b"U,!!! U,!!!\n", 1),
                       (b"B,Zg==\n", 1), (b"\n\n", 0)):
            with self.assertRaises(ValueError):
                pairs.decode(raw, n)

    def test_control_gate_and_failure_denominator(self):
        rows = controls(self.plan)
        rows[0].update(typed=[0, "0" * 64])
        report, groups = pairs.summarize(rows, self.plan)
        self.assertEqual(report["coverage"]["all"], {"unattempted": 3})
        self.assertFalse(any(groups.values()))
        rows = controls(self.plan)
        rows.extend([sample("c2rpqs/504", self.fixed), sample("c2rpqs/507", self.a),
                     dict(case="c2rpqs/469", status="client_timeout", wall_ns=1, aborted=True, start=1)])
        report, groups = pairs.summarize(rows, self.plan)
        self.assertEqual(report["coverage"]["blank"], {"missing_blank": 1, "isolated": 1})
        self.assertEqual(report["coverage"]["memory"], {"client_timeout": 1})
        self.assertEqual(list(groups["isolated"]), ["c2rpqs/507"])
        rows[-1].update(typed=[1, "0" * 64])
        with self.assertRaisesRegex(ValueError, "partial claim"):
            pairs.summarize(rows, self.plan)

    @unittest.skipUnless(os.environ.get("WDBENCH"), "requires pinned private Queries/")
    def test_disjoint_exports_and_replay(self):
        source = Path(os.environ["WDBENCH"])
        plan, _ = pairs.registered(source)
        self.assertEqual(sum(plan["scope"]["exact_in_cap"].values()), 1266)
        self.assertEqual(sum(plan["shapes"].values()), 29)
        rows = controls(plan) + [sample("c2rpqs/504", self.a), sample("c2rpqs/507", 2 * self.a),
                                 sample("c2rpqs/469", self.fixed)]
        syntax = "".join(plan["syntax"][k] + "\n" for k in plan["order"])
        runtime = dict(graph=plan["graph"], registration=pairs.REGISTRATION, engine=pairs.ENGINE,
                       syntax=pairs.digest(syntax.encode()), classes={"HdtPairs.class": "0" * 64},
                       jars=pairs.digest(pairs.encoded(pairs.java.dependencies()[1])))
        with TemporaryDirectory() as folder:
            directory = Path(folder) / "capture"
            # Exercise acquisition through the CLI, including the transition from the Java
            # worker command back to the selected collect action. No graph or JVM is opened.
            argv = ["hdt_pairs", "collect", str(source), str(directory),
                    "--store", "graph", "--index", "foq", "--tool", "tool"]
            with (patch.object(pairs.sys, "argv", argv),
                  patch.object(pairs.sys, "stdout", SimpleNamespace(buffer=BytesIO())),
                  patch.object(pairs, "compile_tool", return_value=(["java"], runtime)),
                  patch.object(pairs.java, "graph_args", return_value=(["base"], ["tail"])),
                  patch.object(pairs, "identity", return_value=[]),
                  patch.object(pairs, "session", return_value=nullcontext()),
                  patch.object(pairs, "observe", side_effect=rows)):
                self.assertEqual(pairs.main(), 0)
            ledger = directory / "samples.jsonl"
            self.assertTrue((directory / "ordinary.json").exists())
            report, docs = pairs.verify(source, directory)
            fresh = Path(folder) / "replay"
            self.assertEqual(pairs.export_capture(source, directory, fresh), (report, docs))
            for original in directory.iterdir():
                self.assertEqual(original.read_bytes(), (fresh / original.name).read_bytes())
            self.assertEqual(report["coverage"]["all"], {"ordinary": 1, "isolated": 2})
            self.assertEqual(list(docs["ordinary"]["answers"]), ["c2rpqs/469"])
            self.assertTrue(docs["ordinary"]["answers"].keys().isdisjoint(docs["isolated"]["answers"]))
            self.assertNotIn("blank_node_check", docs["ordinary"])
            self.assertEqual(docs["isolated"]["blank_node_check"], "isolated-v1")
            self.assertNotIn("private", ledger.read_text())
            ledger.write_text(ledger.read_text().rstrip())
            with self.assertRaisesRegex(ValueError, "unterminated"):
                pairs.verify(source, directory)


if __name__ == "__main__":
    unittest.main()
