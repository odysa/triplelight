"""Offline checks for the registered input, arithmetic and per-stage acceptance."""
from collections import Counter
from copy import deepcopy
import json
import unittest

from . import acquire, comparison, fixtures, java, plan
from audit_pack import parse
from prepare import digest


class Registration(unittest.TestCase):
    def test_closed_scope(self):
        record = acquire.registration()
        selection = plan.cohort(record["shapes"])
        for key, value in selection.items():
            self.assertEqual(value, record[key])
        self.assertEqual([len(record[k]) for k in ("focus", "extension", "controls", "joined")], [384, 41, 14, 55])
        expected = {"single_bgps": 74, "multiple_bgps": 126, "opts": 143}
        actual = Counter(key.split("/")[0] for key in record["focus"] if record["shapes"][key][0] == "stars")
        self.assertEqual(actual, expected)
        self.assertEqual(len(plan.DIRECT), 1459)
        self.assertEqual(sum(x[0] == "stars" for x in record["shapes"].values()), 1148)

    def test_small_typed_graph(self):
        receipt = parse((java.EVIDENCE / "fixtures.json").read_bytes())
        corpus = list(fixtures.examples())
        expected = [fixtures.solve(fixtures.GRAPH, *case) for case in corpus] + [4**32]
        self.assertEqual(receipt["counts_sha256"], digest(json.dumps(expected).encode()))
        self.assertEqual(receipt["cases"], 411)
        self.assertEqual(receipt["scan"]["statuses"]["stars"], 165)
        self.assertEqual(receipt["join"]["statuses"]["count"], 406)
        self.assertEqual(receipt["join"]["statuses"]["overflow"], 1)
        a, b, p = fixtures.A, fixtures.B, fixtures.P
        self.assertEqual(fixtures.solve([(a, p, b)], [("?x", p, "?x")], []), 0)
        self.assertEqual(fixtures.solve([(a, p, a), (a, p, b)], [("?x", p, "?x")], []), 1)

    def test_incomplete_join(self):
        examples = [b"J 1 timeout - 1 1 0 0 0\nE 1\n", b"J 0 count - 1 1 0 0 0\nE 1\n",
                    b"J 0 timeout 0 1 1 0 0 0\nE 1\n", b"J 0 count 1 1 1 0 0 0\n",
                    b"J 0 count 01 1 1 0 0 0\nE 1\n", b"J 0 count 1 1 1 0 0 0\nE 1"]
        for item in examples:
            with self.assertRaises(ValueError):
                java.unpack(item, 1, "join")
        records = java.unpack(b"J 0 work - 2 1 0 0 0\nJ 1 count 0 2 1 0 0 0\nE 2\n", 2, "join")[1]
        self.assertIsNone(records[0]["rows"])
        self.assertEqual(records[1]["rows"], 0)

    def test_graph_plan_and_pressure(self):
        record = deepcopy(acquire.registration())
        record["joined"] = ["a"]
        for line in (b"J 0 count 5 20000001 1 0 1 0\n", b"J 0 count 5 1 150000001 0 1 0\n",
                     b"J 0 count 5 1 1 0 2 0\n"):
            with self.assertRaises(ValueError):
                acquire.validate(line + b"E 1\n", record, "join")
        result = acquire.validate(b"J 0 work - 20000001 1 0 1 0\nE 1\n", record, "join")
        self.assertIsNone(result["a"]["rows"])
        with self.assertRaises(ValueError):
            java.unpack(b"H 9 3 2 1 0 2 1\nR 0 stars 1 0 -\nE 1\n", 1, "scan")

    def test_disputes_are_preserved(self):
        a = {"x": dict(rows=0), "y": dict(rows=None), "z": dict(rows=3)}
        b = {"x": dict(rows=1), "y": dict(rows=2), "z": dict(rows=3)}
        sizes, matches, differences = comparison.combine(dict(scan=a, join=b))
        self.assertEqual(differences, {"x": [0, 1]})
        self.assertEqual(matches, {"join": 1})
        self.assertEqual(sizes["y"], ("hdt_join", 2))
        stats = comparison.group(["x", "y"], sizes, {"x": ["timeout", None], "y": ["ok", 0]})
        self.assertEqual(stats["cases"]["zero"], 1)
        self.assertEqual(stats["disagreements"]["y"], dict(status="ok", archived=0, reference=2))
