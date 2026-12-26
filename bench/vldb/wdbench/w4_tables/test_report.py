"""Run only against the static public W4 gate and small in-memory edge cases."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import report

GATE = Path(sys.argv.pop(1)) if len(sys.argv) > 1 and not sys.argv[1].startswith("-") else HERE.parents[2] / "results/wd-linux-expanded-01/gate"


class GateFixture(unittest.TestCase):
    def test_order_coverage_and_no_full_panel_in_gate(self):
        doc = report.summarize(GATE, report.GATE, "gate")
        self.assertEqual(doc["assignments"], 4 * 30)
        self.assertEqual(doc["primary"]["n"] + doc["no_primary"]["n"], 30)
        self.assertEqual(len(doc["pairs"]), 6)
        self.assertFalse(doc["reference_limits"])
        self.assertFalse(report.caution(doc))
        for slot, run in doc["runs"].items():
            self.assertEqual(run["complete"] + run["failed_attempts"] + run["unattempted"], 30)
            self.assertEqual(sum(run["outcomes"].values()), 30)
            for ref, key in (("primary_v3", "primary"), ("no_primary", "no_primary")):
                self.assertEqual(sum(run["by_reference"][ref].values()), doc[key]["n"])
        for pair in doc["pairs"].values():
            self.assertEqual(sum(pair["transitions"].values()), 30)
            for key in ("matches", "completion"):
                self.assertEqual(pair[key+"_both"] + pair[key+"_neither"] +
                                 len(pair["gained_"+key]) + len(pair["lost_"+key]), 30)
        for timing in doc["timing"].values():
            for view in timing.values():
                self.assertEqual(view["faster"] + view["ties"] + view["slower"], view["support"]["n"])
                self.assertEqual(view["X"]["total"] - view["P"]["total"], view["X_minus_P"]["total"])
        md = report.markdown(doc)
        self.assertTrue(md.startswith(b"# W4 gate fixture"))
        self.assertIn(b"Arithmetic and layout check only", md)
        self.assertIn(b"oversized_bytes", md)
        self.assertNotIn(b"W4 outcomes on the W5 diagnostic IDs", md)
        self.assertNotIn(str(GATE).encode(), md)

    def test_wrong_pin_or_scope(self):
        for pin, suite in ((report.GATE, "full"), ("0"*64, "gate"), ("0"*64, "full")):
            with self.subTest(suite=suite), self.assertRaises(ValueError):
                report.summarize(GATE, pin, suite)

    def test_corrupt_archive(self):
        original = Path.read_bytes
        def read(path):
            return original(path) + (b" " if path.name == "X-http.json.gz" else b"")
        with patch.object(Path, "read_bytes", read), self.assertRaisesRegex(ValueError, "digest"):
            report.summarize(GATE, report.GATE, "gate")

    def test_inconsistent_arithmetic(self):
        for mutation, error in (("clock", "latency"), ("mask", "mask"), ("net", "gain or loss"),
                                ("refusal", "disposition"), ("hdt", "HDT")):
            inputs = report.load(GATE, report.GATE, "gate")
            source, cases, ledgers, extra = inputs
            if mutation == "clock":
                source["timing"]["ids"]["paired_native_ns"]["X_minus_P"]["p95"] += 1
            elif mutation == "mask":
                cases[0]["verified_mask"] = "bad"
            elif mutation == "net":
                source["pairs"]["P-http/X-http"]["lost_matches"].append(cases[0]["case"])
            elif mutation == "refusal":
                next(row for row in ledgers["P-http"].values()
                     if row["status"] == "oversized_bytes")["status"] = "memory_limit"
            else:
                extra["results"]["X-ids"]["witness"]["schedule"]["n"] += 1
            with self.subTest(mutation=mutation), patch.object(report, "load", return_value=inputs):
                with self.assertRaisesRegex(ValueError, error):
                    report.summarize(GATE, report.GATE, "gate")

    def test_primary_review_suppresses_clocks(self):
        inputs = report.load(GATE, report.GATE, "gate")
        inputs[0].update(issues=["fixture_issue"], timing=None)
        with patch.object(report, "load", return_value=inputs):
            doc = report.summarize(GATE, report.GATE, "gate")
        self.assertTrue(report.caution(doc))
        self.assertFalse(doc["timing"])
        self.assertIn(b"withheld paired timing", report.markdown(doc))

    def test_posthoc_review_does_not_change_primary(self):
        inputs = report.load(GATE, report.GATE, "gate")
        inputs[-1]["conflicts"].append("X-http.pairs")
        with patch.object(report, "load", return_value=inputs):
            doc = report.summarize(GATE, report.GATE, "gate")
        self.assertTrue(report.caution(doc))
        self.assertTrue(doc["timing"])
        self.assertEqual(doc["runs"]["P-ids"]["correct"], inputs[0]["runs"]["P-ids"]["timing"]["correct"])


class Arithmetic(unittest.TestCase):
    def test_nearest_rank_and_signed_deltas(self):
        self.assertEqual(report.distribution(range(1, 101)),
                         {"n": 100, "total": 5050, "p50": 50, "p95": 95, "p99": 99})
        keys = ["b", "a", "c", "d", "e"]
        def rows(values):
            return {k: {"t": t, "typed": [0]} for k, t in zip(keys, values)}
        view, worst = report.contrast(rows([20, 10, 40, 55, 12]), rows([30, 20, 10, 55, 13]), keys, "t")
        self.assertEqual(view["X_minus_P"]["p50"], 1)
        self.assertNotEqual(view["X_minus_P"]["p50"], view["X"]["p50"] - view["P"]["p50"])
        self.assertEqual([r["case"] for r in worst], ["a", "b", "e"])
        self.assertEqual(view["over_1_5x"], ["a"])
        self.assertEqual((view["slower"], view["ties"], view["faster"]), (3, 1, 1))

    def test_trim_by_pair_maximum_and_omit_one(self):
        left = {"b": {"t": 100}, "a": {"t": 8}, "c": {"t": 11}}
        right = {"b": {"t": 9}, "a": {"t": 100}, "c": {"t": 9}}
        result = report.sensitivity(left, right, list(left), "t")
        self.assertEqual(result, dict(omitted=["a"], remaining=2, remaining_delta_ns=-93,
                                      leave_one_min_ns=-93, leave_one_max_ns=90))
        self.assertIsNone(report.sensitivity({}, {}, [], "t")["leave_one_min_ns"])
        rows = {i: {"t": 1} for i in range(101)}
        self.assertEqual(report.sensitivity(rows, rows, list(rows), "t")["omitted"], [0, 1])

    def test_empty_and_invalid_clock(self):
        view, worst = report.contrast({}, {}, [], "t")
        self.assertIsNone(view["X_minus_P"]["p99"])
        self.assertFalse(worst)
        for value in (0, -1, True, 1.2):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "clock"):
                report.contrast({"a": {"t": value}}, {"a": {"t": 1}}, ["a"], "t")


if __name__ == "__main__":
    unittest.main()
