"""Connect the independent scalar certificate to the distinct product and output checks."""

from collections import Counter
from pathlib import Path
import unittest

from factor_compressed_receipts import read
from factor_compressed_trials import MODES
from factor_hdt_capture import Selection
from factor_hdt_oracle import BYTE_LIMIT, ROW_LIMIT
from factor_hdt_summary import observed, semantic
from factor_scope import digest

ROOT = Path(__file__).resolve().parents[2] / "results/optional-hdt"
SHA256 = "989817dccd9da80ffe680d7af27dc2d6b42303006bde1d64b482cd793ed41b85"


class Audit(unittest.TestCase):
    def test_independent_ledger_and_worker_comparisons(self):
        report = read(ROOT / "report.json")
        self.assertEqual(digest((ROOT / "report.json").read_bytes()), SHA256)
        self.assertEqual(read(ROOT / "schedule.json"), report["schedule"])
        tiers = dict(typed=26, blank=3, native=11, open=7)
        self.assertEqual(report["schedule"]["tiers"], tiers)
        totals = Counter()
        for tier, n in tiers.items():
            exam = report["groups"][tier]
            self.assertEqual(exam["assigned"], n)
            self.assertEqual(sum(exam["outcomes"].values()), n)
            self.assertEqual(set(exam["workers"]), set(MODES))
            for mode, results in exam["workers"].items():
                self.assertEqual(sum(results.values()), n)
                totals.update(results)
            checks = Counter(exam["checks"])
            self.assertEqual(checks["complete_scalars"], exam["outcomes"].get("ok", 0))
            self.assertEqual(checks["ok"] + checks["oversized_bytes"] + checks["oversized_rows"],
                             checks["complete_scalars"])
            if tier == "typed":
                self.assertEqual(checks["bag_match"] + checks["bag_mismatch"], checks["complete_scalars"])
            if tier != "open":
                self.assertEqual(checks["length_match"] + checks["length_mismatch"], checks["complete_scalars"])
        self.assertEqual(sum(totals.values()), 423)

    def test_products_and_bounds_reconcile(self):
        report = read(ROOT / "report.json")
        products, bounds = (read(ROOT / n) for n in ("products.json", "bounds.json"))
        for table in (products, bounds):
            self.assertEqual(table["reference"], SHA256)
            self.assertEqual((table["row_limit"], table["byte_limit"]), (ROW_LIMIT, BYTE_LIMIT))
        for tier, exam in report["groups"].items():
            geometry = Counter(products["groups"][tier])
            tests = Counter(bounds["groups"][tier]["observations"])
            buckets = Counter(bounds["groups"][tier]["categories"])
            self.assertEqual(tests["checked"], geometry["checked"])
            self.assertEqual(tests["checked"], exam["outcomes"].get("ok", 0))
            self.assertEqual(tests["rows"], geometry["output_rows"])
            self.assertEqual(tests["exceeds_rows"], geometry["above_row_limit"])
            self.assertEqual(geometry["component_rows"], exam["work"]["leaves"])
            self.assertEqual(sum(buckets.values()), exam["assigned"])
            self.assertEqual(geometry["disconnected"], 7 if tier == "open" else 0)
            for name, field in (("json", "exceeds_json"), ("rows", "exceeds_rows"),
                                ("row_buffer", "exceeds_row_budget")):
                self.assertEqual(tests[field], sum(n for key, n in buckets.items() if name in key.split("+")))

    def test_standalone_summary_agrees_with_historical_reduction(self):
        report = read(ROOT / "report.json")
        summary = read(ROOT / "summary.json")
        self.assertEqual(summary["registration"], digest((ROOT / "schedule.json").read_bytes()))
        self.assertEqual(summary["outcomes"], "b5fa165d8a7c67be85204dc8978efb2d8915224a97c78e3fa4d874a849f8ed0d")
        for group in ("products", "bounds"):
            detail = read(ROOT / f"{group}.json")
            self.assertEqual(summary[group], {k: v for k, v in detail.items() if k != "reference"})
        observations = Counter()
        visits = 0
        for tier, info in report["groups"].items():
            self.assertEqual(summary["reference"][tier], {k: v for k, v in info.items() if k != "workers"})
            for name in ("raw_constants", "alias_constants", "mapped_hits"):
                self.assertEqual(info["work"][name], 0)
            visits += info["work"]["visits"]
            observations.update(summary["observed"][tier])
        self.assertEqual(visits, 119934079)
        self.assertEqual(observations, dict(bags=29, rows=122293, required_bound=122293, optional_bound=272581,
                                            optional_unbound=214200, rows_with_unbound=67646))

    def test_only_mandatory_slots_are_required(self):
        query = b"SELECT * WHERE { ?x1 <urn:p> ?x2 OPTIONAL { ?x1 <urn:q> ?x3 } }"
        item = Selection(query, ("x1", "x2", "x3"), "typed")
        values = {k: {"type": "uri", "value": "urn:a"} for k in item.variables}
        two = {"x1": values["x1"], "x2": values["x2"]}
        self.assertEqual(observed(item, [values, two]), dict(bags=1, rows=2, required_bound=4,
                         optional_bound=1, optional_unbound=1, rows_with_unbound=1))
        for bad in ({"x1": values["x1"]}, dict(values, x4=values["x1"])):
            with self.assertRaises(ValueError):
                observed(item, [two, bad])

    def test_no_partial_answer_commitment(self):
        item = Selection(b"synthetic", ("x1",), "blank")
        row = dict(status="ok", scalar="digest", bag_status="ok", bag={"status": "unsupported_bnode"})
        self.assertEqual(semantic(item, row)["comparison"], "length_only")
        self.assertNotIn("typed", semantic(item, row))
        self.assertNotIn("comparison", semantic(item, dict(row, bag_status="oversized_rows")))
        self.assertNotIn("scalar", semantic(item, dict(row, status="timeout")))
