"""Legal causal observations, onset of the intentional split and adverse cases."""

import unittest
from fractions import Fraction

from .batch_cap import fan
from .batch_padding import crossings, deliberate, policy, width
from .batch_padding_cases import colors, partitions, scans
from .batch_padding_receipts import replay


class PaddingTests(unittest.TestCase):
    def test_observed_runs_close_without_a_fictitious_extra_endpoint(self):
        # A two-slot batch, two singletons, then another wide batch.
        # Its first owner must be empty after a run of exactly three.
        first, runs = colors((2, 3, 4, 6), 3)
        self.assertEqual(first, (None, 1, 1, 1, None, 0))
        self.assertEqual(runs, ((0, 0, 0), (3, 0, 0), (1, 0, 0)))
        self.assertEqual(next(partitions())[0], "colors")
        self.assertEqual(width(3, 2, 2)[2:4], (Fraction(9, 5),) * 2)
        self.assertEqual(width(3, 8, 3)[2:4], (Fraction(2),) * 2)

    def test_onset_is_available_capacity_before_clipping_to_readiness(self):
        base = fan(8, 24, 7)
        rule = deliberate(8, 2, 4)
        self.assertEqual(rule, (2, 4, Fraction(7, 3)))
        self.assertEqual(policy(base, 4, rule[0])[:5], (8, 9, 10, 14, 18))
        self.assertIsNone(deliberate(4, 2, 2))
        self.assertIsNone(deliberate(8, 1, 4))
        trial = list(crossings(8, 2, 4, *rule))
        self.assertTrue(any(key[-2:] == ((1,), 7) and row[1] == 4 for _, key, row in trial))

    def test_more_fixed_seeks_are_a_real_loss(self):
        rule = deliberate(8, 2, 4)
        for arm, _, (_, _, _, ordinary, actual) in scans(8, 2, 4, *rule):
            if arm == "separated":
                self.assertEqual(actual.fixed, 2 * ordinary.fixed)
                self.assertGreater(actual.total, ordinary.total)

    def test_commitment_and_remaining_discrepancies(self):
        report = replay(full=False)
        self.assertEqual(
            report["ordered_sha256"],
            "2a8986c2ce1c478ba2d849e2630f21b646c26cbd4ae3c98755c948d8509aa2d0",
        )
        self.assertEqual(report["checks"]["direct_bills"], 11659)
        self.assertEqual(report["minimax"], dict(color=30, padded=15, prior_exact=2095, open=36))
        self.assertEqual(report["comparison"]["shift_costlier"], 68)
