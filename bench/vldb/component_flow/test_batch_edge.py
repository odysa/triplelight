"""Boundary cases, shared-trigger transfer, and the pinned analytic census."""

import unittest
from fractions import Fraction

from .batch_edge import bounds, prices
from .batch_edge_cases import coupled, inspect, paired, shifted
from .batch_edge_receipts import replay


class EdgeTests(unittest.TestCase):
    def test_a_sparse_pair_crossing_beats_the_unpaired_surcharge(self):
        arms = prices(4, 2, 2)
        self.assertEqual(arms["ordinary"], arms["boundary"])
        self.assertEqual(arms["coupled"], Fraction(19, 9))
        for terminal in (False, True):
            n, optimum, comparison, actual = inspect(coupled(4, 2, 2, 64, terminal), 2, arms["coupled"])
            self.assertEqual(n, 11)
            self.assertEqual(optimum, comparison)
            self.assertGreater(actual.total, 2 * optimum.total)
            self.assertEqual(actual.primary, n + 64 * 9 - 3 - 2 * terminal)

    def test_saturation_price_does_not_imply_minimax(self):
        lower, _, upper, arms, _ = bounds(4, 2, 2)
        self.assertEqual(lower, upper)
        self.assertLess(upper, max(arms.values()))
        self.assertLess(bounds(4, 3, 2)[0], bounds(4, 3, 2)[2])
        criterion = bounds(4, 4, 2)
        self.assertTrue(criterion[-1])
        self.assertEqual(criterion[0], criterion[2])
        with self.assertRaises(ValueError):
            prices(3, 2, 1)

    def test_one_owner_first_and_shortened_endpoint(self):
        for first in (1, 2):
            h, k, d, q = 4, 2, 2, 16
            for final in (False, True):
                _, reference, _, result = inspect(shifted(h, k, d, q, first, final), d, Fraction(19, 9))
                self.assertEqual(result.fixed, (4 - first) * reference.fixed)

    def test_finite_comparison_can_be_strictly_suboptimal(self):
        _, optimum, comparison, _ = inspect(paired(2, 3, 2), 2, Fraction(2))
        self.assertLess(optimum.total, comparison.total)

    def test_replay_commitment_includes_every_prior_discrepancy(self):
        report = replay(full=False)
        self.assertEqual(
            report["ordered_sha256"],
            "f11eaa15f2ef83a217d494b3b28048548763574cc5290ffbd8e7b459ba1a6097",
        )
        self.assertEqual(report["geometry"]["intervals"], 1025799)
        self.assertEqual(report["checks"]["direct_bills"], 3375)
        self.assertEqual(report["minimax"]["new_equalities"], 699)
        self.assertEqual(sum(map(len, report["open_bound_differences"].values())), 81)
