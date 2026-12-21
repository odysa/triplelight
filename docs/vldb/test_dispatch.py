"""Pair complete answers only, while retaining missing, censored and discrepant outcomes."""

import unittest

from . import dispatch
from .full_logs import Attempt


class MatchedCoverage(unittest.TestCase):
    def test_censoring_and_cohorts(self):
        first = [Attempt("a", [2, "a"], 2, 30, 24), Attempt("b", [8, "b"], 8, 7, 4),
                 Attempt("c", "timeout", None, 40, None), Attempt("d", "oversized_rows", 9, 20, None)]
        second = [Attempt("a", [2, "a"], 2, 20, 12), Attempt("b", [8, "b"], 8, 12, 8),
                  Attempt("c", [6, "c"], 6, 22, 20), Attempt("d", [9, "wrong"], 9, 9, 5)]
        for left in (first, first[::-1]):
            a = {x.case: x for x in left}
            b = {x.case: x for x in second}
            x = dispatch.statuses(left, dict(no_reference={}, mismatches={}, matched={"queries": 2}))
            y = dispatch.statuses(second, dict(no_reference={"c": 6}, mismatches={"d": 9},
                                               matched={"queries": 2}))
            compared = dispatch.compare((a, x), (b, y), {"a", "c"})
            self.assertEqual(compared["common"]["geometric"], 1)
            self.assertEqual(compared["common"]["ratio_of_sums"], 28/20)
            self.assertEqual(compared["observed"]["geometric"], 2)
            self.assertEqual(compared["outside"]["geometric"], 0.5)
            self.assertEqual(compared["status_changes"], {"c": ["timeout", "no_reference"],
                                                          "d": ["oversized_rows", "mismatch"]})
            counts = dispatch.coverage({"a", "c"}, a, x)
            self.assertEqual(counts["assigned_wall_ns"], 70)
            self.assertEqual(counts["matched_ns"], 24)
            self.assertEqual(counts["matched"], 1)
            self.assertEqual(counts["status"], {"matched": 1, "timeout": 1})
        self.assertIsNone(dispatch.ratio([], {}, {})["geometric"])

    def test_refuse_incomplete_supplement_before_printing_any_row(self):
        pairs = {"ids": {"base/meeting": {}}, "http": {}}
        with self.assertRaisesRegex(ValueError, "missing table comparisons: ids/forward.*http/meeting"):
            next(dispatch.table({"matched_pairs": pairs}))

    def test_primary_archives(self):
        result = dispatch.report(cases=True)
        data = result["eligibility"]
        self.assertEqual((data["queries"], data["queries_with_checks"], data["path_checks"]),
                         (2658, 240, 280))
        self.assertEqual(len(data["eligible"]), 10)
        self.assertEqual(len(result["cases"]), 2658)
        self.assertTrue(result["cases"]["c2rpqs/143"]["eligible"])
        self.assertFalse(result["cases"]["c2rpqs/526"]["eligible"])
        for mode, losses in (("ids", 541), ("http", 728)):
            primary = result["matched_pairs"][mode]["base/meeting"]
            self.assertEqual(primary["common"]["slower"], losses)
            self.assertEqual([primary[k]["queries"] for k in ("common", "observed", "outside")],
                             [1211, 9, 1202])


if __name__ == "__main__":
    unittest.main()
