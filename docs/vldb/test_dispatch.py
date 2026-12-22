"""Pair complete answers only, while retaining missing, censored and discrepant outcomes."""

import unittest

from . import dispatch, quantile_bounds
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

    def test_independent_pair_does_not_cross_deployments(self):
        candidates = ("forward", "reverse", "heuristic", "paired", "meeting")
        pairs = {m: {"base/" + k: {} for k in candidates} for m in ("ids", "http")}
        pairs["ids"]["base/independent"] = {}
        with self.assertRaisesRegex(ValueError, "missing table comparisons: http/independent"):
            next(dispatch.table({"matched_pairs": pairs}, extended=True))
        pairs["http"]["base/independent"] = {}
        jobs = [dispatch.OBSERVER, *range(14)]
        coverage = {n: {"scores": {"matched": dict(queries=1211, rows=8880047, cases_sha256="a")}}
                    for n in jobs}
        coverage[2]["scores"]["matched"]["cases_sha256"] = "b"
        with self.assertRaisesRegex(ValueError, "different matched cohort"):
            next(dispatch.table(dict(matched_pairs=pairs, coverage=coverage), extended=True))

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

    def test_distinct_objectives_and_shared_rank(self):
        # Median and maximum can be restored by a single displaced clock.
        self.assertEqual(quantile_bounds.bounds([0, 1, 2, 3], [1, 2, 3, 4], 0), (1, 2, 3))
        # Two more free slots move the median off the first tied group.
        self.assertEqual(quantile_bounds.bounds([2]*100, [1]*50+[2]*48+[7]*2, 0), (52, 60, 2))
        self.assertEqual(quantile_bounds.bounds([2]*100, [1]*50+[2]*48+[7]*4, 2), (0, 0, 2))


if __name__ == "__main__":
    unittest.main()
