"""Public checks require no installation, graph export or private store."""
import copy
import json
import unittest

from .dispatch import validate
from .mixed import ALPHAS, report as mixed_report, square
from .report import RESULTS, check, compare_cases, lines, report, wd_cases


class PublicChecks(unittest.TestCase):
    def test_recompute_registered_cases_and_all_aggregates(self):
        self.assertEqual(report(RESULTS), json.loads((RESULTS / "report.json").read_bytes()))

    def test_mixed_arms_and_reject_invalid_credits(self):
        folder = RESULTS / "mixed"
        self.assertEqual(mixed_report(RESULTS), json.loads((folder / "report.json").read_bytes()))
        rows = lines(folder / "wdbench.jsonl")
        ledger = json.loads((folder / "dispatch.json").read_bytes())
        for field in ("alpha", "funded", "dual"):
            altered = copy.deepcopy(ledger)
            altered["runs"][0][field] += 1
            with self.assertRaises(ValueError):
                validate(altered, rows, weighted=True)

    def test_synthetic_endpoint_costs(self):
        folder = RESULTS / "mixed"
        rows = lines(folder / "tradeoff.jsonl")
        self.assertEqual(len(rows), 12)
        for n in (16, 64, 256):
            selected = [r for r in rows if r["id"].endswith("-" + str(n))]
            self.assertEqual(len(selected), 4)
            plans = [square(n, m) for m in range(n+1)]
            for row in selected:
                self.assertEqual(row["posting_opt"], min(u for u, _ in plans))
                self.assertEqual(row["delivery_opt"], min(d for _, d in plans))
                for a in ALPHAS:
                    arm = row["weighted"][str(a)]
                    self.assertEqual(arm["opt"], min(a*u+d for u, d in plans))
                    self.assertEqual(arm["paid"], a*arm["items"]+arm["events"])
                    self.assertLessEqual(arm["paid"], 2*arm["opt"])
        rows = lines(folder / "tails.jsonl")
        self.assertEqual(len(rows), 30)
        for row in rows:
            name, size = row["id"].rsplit("-", 1)
            n = int(size)
            if name == "cheap-misses":
                self.assertEqual(row["memo"]["events"], 10*n)
                self.assertEqual(row["union"]["events"], 2*n*n+7*n+1)
                self.assertEqual(row["posting_opt"], 4*n+1)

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
