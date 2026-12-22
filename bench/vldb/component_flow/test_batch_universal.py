"""Formula, threshold onset, endpoint losses and prior commitments."""

import unittest
from fractions import Fraction

from .batch_cap import Capacity, fan
from .batch_universal import Choice, policy, select
from .batch_universal_checks import audit, bands
from .batch_universal_receipts import replay


class CompleteTests(unittest.TestCase):
    def test_scalar_and_small_interleaving_prices(self):
        for invalid in ((0, 1, 1), (4, 3, 5), (1, True, 1)):
            with self.assertRaises(ValueError):
                select(*invalid)
        self.assertEqual(select(4, 3, 2).price, Fraction(24, 11))
        self.assertEqual(select(4, 2, 2).price, 2)
        self.assertEqual(select(6, 2, 3), Choice(Fraction(11, 5), ("onset",), 1, (3, 3)))
        self.assertEqual(select(10**9, 3, 1).price, Fraction(4 * 10**9, 3 + 10**9))
        self.assertEqual(select(10**9, 1, 10**9).price, Fraction(4, 3))

    def test_early_is_required_and_the_new_endpoints_are_distinct(self):
        choice, _ = audit(34, 2, 9)
        self.assertEqual(choice, Choice(Fraction(31, 11), ("onset",), 5, (10, 14)))
        missed = list(bands(34, 2, 9, choice))[-1]
        self.assertEqual(missed, ("late", (34, 2, 9, 9), (2, Fraction(20, 7), Fraction(31, 11))))
        base = fan(34, 102, 33)
        for extra in range(7):
            limit = Capacity(base.ready, 34, 16, base.budget + 8 * extra)
            for threshold in range(10, 15):
                cuts = policy(limit, 9, threshold, 5)
                self.assertEqual(cuts[1], 35 if threshold >= 9 + extra else 43 + extra)
        self.assertEqual(select(134, 2, 30).thresholds, (32, 42))

    def test_full_commitment_and_reciprocal_losses(self):
        report = replay(full=False)
        self.assertEqual(
            report["ordered_sha256"],
            "d59c3bd77f045fa228597c208aa5c2d5bae83c4ffa579236e3a668cac9616142",
        )
        self.assertEqual(report["records"]["grid"], 148992)
        self.assertEqual(report["checks"]["crossings"], 430457)
        self.assertEqual(report["checks"]["earlier_required"], 75)
        self.assertEqual(report["checks"]["direct_bills"], 1320)
        effects = report["paired_by_candidate_control_target"]
        self.assertEqual(effects["low/exact/exact"]["lower"], 3)
        self.assertEqual(effects["low/exact/low"]["higher"], 4)
