"""Public checks require no installation, graph export or private store."""
import copy
import json
import unittest

from .dispatch import validate
from .report import RESULTS, check, compare_cases, lines, report, wd_cases


class PublicChecks(unittest.TestCase):
    def test_recompute_registered_cases_and_all_aggregates(self):
        self.assertEqual(report(RESULTS), json.loads((RESULTS / "report.json").read_bytes()))

    def test_reject_disagreement_truncation_and_freeform_fields(self):
        rows = lines(RESULTS / "wdbench.jsonl")
        ledger = json.loads((RESULTS / "dispatch.json").read_bytes())
        with self.assertRaises(ValueError):
            compare_cases(rows[1:], list(wd_cases()))
        for key, value in (("events", -1), ("items", 4), ("typed", [1, "incorrect"]),
                           ("query", "unexpected"), ("policy", "unsupported")):
            altered = copy.deepcopy(ledger)
            altered["runs"][0][key] = value
            with self.assertRaises(ValueError):
                validate(altered, rows)
        for field in ("items", "reused", "edge_items", "dual", "rounds", "paid"):
            altered = copy.deepcopy(rows[-1])
            altered["union"][field] += 1
            with self.assertRaises(ValueError):
                check(altered)
        ledger["runs"].pop()
        with self.assertRaises(ValueError):
            validate(ledger, rows)
