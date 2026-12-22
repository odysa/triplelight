"""A numerical comparison must retain failures and cannot create an answer by omission."""
import unittest
from collections import Counter
from unittest.mock import patch

from . import projection_comparison as transfer, projection_report
from ..cardinality import volume_acquire, volume_checked, volume_io
from ..cardinality.capture import canonical
from audit_pack import parse
from prepare import digest


class ProjectionComparison(unittest.TestCase):
    def test_partial_measurement(self):
        # A prior zero, a newly checked positive equality, two inequalities and
        # an unmeasured result following two failed attempts are all distinct.
        intervals = {"a": (0, 0, 0), "b": (100, 103, 100), "c": (4, 6, 5), "d": (3, None, None),
                     "e": (400_000, 400_000, 400_000), "f": (6, 9, 9)}
        guesses = {"a": 0, "b": 100, "e": 400_000}
        measured = {"a": ("primary", 0), "b": ("repeat", 100), "c": ("secondary", 5),
                    "d": ("repeat", 3), "f": ("secondary", 7)}
        data = transfer.summarize(list(intervals), intervals, guesses, measured, {"a": 0},
                                  {"e": ["primary_timeout", "repeat_visits"]})
        self.assertEqual(data["cases"], Counter(assigned=6, finite=5, stricter=2, equality=3,
                         measured=5, nonzero_floor_tested=4, finite_tested=4, unknown_upper_tested=1,
                         stricter_tested=2, equality_tested=2, previously_unmeasured_tested=1,
                         prediction_agreement=2, positive_prediction_agreement=1, strictly_between=1,
                         one_sided_lower_tight=1, one_sided_upper_tight=1))
        self.assertEqual(data["sources"], {"primary": 1, "repeat": 1})
        self.assertEqual(data["untested_equality_attempts"], {"primary_timeout": 1, "repeat_visits": 1})
        self.assertEqual((data["extra_sizes"], data["extra_above_cap"], data["extra_rows"]), (1, 1, 400_000))
        self.assertFalse(data["conflicts"])

    def test_disagreements_at_both_edges(self):
        intervals = {"a": (0, 0, 0), "b": (11, None, None), "c": (4, 9, 6)}
        measured = {"a": ("primary", 1), "b": ("repeat", 10), "c": ("secondary", 7)}
        data = transfer.summarize(list(intervals), intervals, {"a": 0}, measured, {}, {})
        self.assertEqual(set(data["conflicts"]), set(intervals))
        self.assertEqual(data["cases"]["prediction_agreement"], 0)
        for field in ("intervals_consistent", "original_agreement"):
            flags = {"intervals_consistent": True, "original_agreement": True, field: False}
            with patch.object(transfer, "compare", return_value=(flags, {"x": 1})), self.assertRaises(ValueError):
                transfer.counts(None)

    def test_bad_intervals(self):
        for interval, prediction in [((False, None, None), {}), ((2, None, 2), {}), ((1, 2, 3), {}),
                                     ((1, 1, 1), {}), ((2, 2, 2), {"a": 1}), ((2, 3, 3), {"a": 2})]:
            with self.subTest(interval=interval), self.assertRaises(ValueError):
                transfer.summarize(["a"], {"a": interval}, prediction, {}, {}, {"a": []})

    def test_frozen_comparison(self):
        data = parse((transfer.EVIDENCE / "checked.json").read_bytes())
        record = volume_acquire.registration()
        self.assertEqual(data["prior_projection"], projection_report.RECEIPT)
        self.assertEqual(data["admissions"], volume_checked.RECEIPT)
        observed = volume_checked.counts(include_repeat=True, include_secondary=True)
        self.assertEqual(sum(c["cases"]["measured"] for c in data["summaries"].values()), len(observed))
        prior = parse((volume_io.EVIDENCE / "verified.json").read_bytes())
        self.assertEqual(data["measured_sha256"], digest(canonical(prior)))
        for cohort, stats in data["summaries"].items():
            sizes, totals = stats["cases"], set(record[cohort])
            self.assertEqual(sizes["assigned"], len(totals))
            self.assertEqual(sizes["measured"], len(totals.intersection(observed)))
            self.assertEqual(sizes["finite_tested"] + sizes["unknown_upper_tested"], sizes["measured"])
            self.assertEqual(sum(stats["sources"].values()), sizes.get("equality_tested", 0))
        self.assertEqual(data["additions"], sum(x["extra_sizes"] for x in data["summaries"].values()))
        self.assertEqual(data["intervals_consistent"], all(not x["conflicts"] for x in data["summaries"].values()))
