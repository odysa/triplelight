"""Checks for the operator matrix and calendar-range counterexamples."""
import csv
import gzip
import json
from pathlib import Path
import unittest

from answers import XSD
from comparison import OPS, PAIRS, assignments, graph, vector
from comparison_report import FIXES, matrices, replay, responses
import exact_release
from request_cost import cost
import windows


ROOT = Path(__file__).resolve().parents[2] / "results/system-sp2-v1"


class Expressions(unittest.TestCase):
    def test_each_pair_has_constant_and_graph_form(self):
        plans = list(assignments(False))
        self.assertEqual(len(PAIRS), 34)
        self.assertEqual(len(graph().splitlines()), 68)
        self.assertEqual(len(set(q for _, _, q in plans)), 68)
        self.assertEqual({source for source, _, _ in plans}, {"graph", "values"})

    def test_unbound_errors_are_distinct_from_boolean_false(self):
        def bit(value):
            return dict(type="literal", datatype=XSD + "boolean", value=value)
        bindings = dict(eq=bit("true"), ne=bit("false"))
        def result():
            return json.dumps(dict(head=dict(vars=list(OPS)), results=dict(bindings=[bindings])))
        self.assertEqual(vector(result()), "YNEEEEEEE")
        bindings["ne"]["datatype"] = XSD + "integer"
        with self.assertRaisesRegex(ValueError, "expected boolean"):
            vector(result())

    def test_donor_reads_can_reverse_storage_savings(self):
        sizes = {"off": {"pos": 600}, "A": {"pos": 500}, "AS": {"pos": 470}}
        data = cost(sizes, 2, [[1, 40, 30]], 10)
        self.assertEqual(data["extra_calls"], 1)
        self.assertEqual(data["two_donors"], 1)
        self.assertEqual(data["layout"]["AS"]["charged"] - data["layout"]["A"]["charged"], 50)
        with self.assertRaisesRegex(ValueError, "reference rank"):
            cost(sizes, 2, [[0, 40, 30], [0, 40, 30]], 10)

    def test_midnight_and_malformed_dates(self):
        cases = list(assignments(True))
        self.assertEqual(len(cases), 10)
        self.assertEqual(sum(source == "alias" for source, _, _ in cases), 4)
        self.assertEqual(windows.expected("utc-valid"), windows.expected("clock-invalid"))
        self.assertNotEqual(windows.expected("date-valid"), windows.expected("clock-valid"))
        self.assertIn(b"2024-02-29T24:00:00", windows.graph())
        self.assertIn(b"2024-02-30", windows.graph())


class Published(unittest.TestCase):
    def test_all_archives(self):
        replay(ROOT)

    def test_releases_preserve_disagreements_and_complete_the_original_89(self):
        primary = json.loads((ROOT / "summary.json").read_text())
        summary = json.loads((ROOT / "comparison.json").read_text())
        for label in ("main", "system"):
            self.assertEqual(primary["equality"][label]["counts"], {"verified": 63, "mismatch": 26})
        for label in FIXES:
            self.assertEqual(summary["equality"][label]["counts"], {"verified": 89})
        expected = {"main": (336, 9), "system": (336, 9), "first": (432, 15), "second": (468, 30)}
        for label, (matches, calendar) in expected.items():
            self.assertEqual(summary["windows"][label]["status"]["match"], calendar)
            for mode in ("ids", "owned", "http"):
                stats = summary["matrix"][label + "-" + mode]
                self.assertEqual(stats, dict(agrees=matches, differs=544 - matches, reference_split=68))
        embedded = {"verified": 14, "unexpected_result": 3}
        self.assertEqual(summary["correction"], dict(ids=embedded, owned=embedded, http={"verified": 17}))

    def test_each_operator_vector_matches_across_interfaces(self):
        with (ROOT / "comparison.csv").open() as f:
            for row in csv.DictReader(f):
                for label in ("main", "system", *FIXES):
                    vectors = {row[label + "-" + mode] for mode in ("ids", "owned", "http")}
                    self.assertEqual(len(vectors), 1, (label, row["case"]))

    def test_omitted_binding_cannot_be_marked_successful(self):
        data = json.loads(gzip.decompress((ROOT / "comparison.json.gz").read_bytes()))
        journal = data["cmp"]["ref"]
        journal[2]["result"]["vector"] = "N"
        with self.assertRaisesRegex(ValueError, "invalid boolean vector"):
            list(responses(journal, "ref", False, {"ref": journal[1]["subjects"]}))

    def test_changed_case_order_is_rejected(self):
        data = json.loads(gzip.decompress((ROOT / "comparison.json.gz").read_bytes()))
        journal = data["windows"]["ref"]
        journal[2], journal[3] = journal[3], journal[2]
        with self.assertRaisesRegex(ValueError, "changed comparison assignment"):
            matrices(data, {"ref": journal[1]["subjects"]})


class CleanRebuild(unittest.TestCase):
    def test_single_revision_and_equal_results(self):
        exact_release.replay(ROOT)
        summary = json.loads((ROOT / "exact.json").read_bytes())
        self.assertEqual(summary["equality"]["counts"], {"verified": 89})
        self.assertEqual(summary["original"], json.loads((ROOT / "comparison.json").read_bytes())["correction"])
        for kind, count in (("operators", 204), ("windows", 30)):
            self.assertEqual(summary[kind]["requests"], count)
            self.assertEqual(summary[kind]["changed_or_incomplete"], [])
        self.assertEqual(summary["windows"]["calendar_errors"], [])

    def test_archived_binary_identity_cannot_cross_releases(self):
        payload = json.loads(gzip.decompress((ROOT / "exact.json.gz").read_bytes()))
        payload["check_equality"][0]["subjects"]["revision"] = FIXES["second"]
        with self.assertRaisesRegex(ValueError, "wrong clean rebuild"):
            exact_release.summary(ROOT, gzip.compress(json.dumps(payload).encode()))
