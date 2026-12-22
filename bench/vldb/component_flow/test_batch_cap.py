"""Boundary cases for reserved-head counts and price checks."""

import unittest
from fractions import Fraction

from .batch_cap import Capacity, hidden, pieces, unit
from .batch_cap_cases import overlap
from .batch_cap_discrete import derive
from .batch_cap_receipts import ROOT, replay
from .batch_cap_verify import envelope, sharp, shifted_trial, widths


class CapacityTest(unittest.TestCase):
    def test_unavailable_bytes_do_not_turn_into_a_free_second_lane(self):
        ready = (4,) * 4
        with self.assertRaises(ValueError):
            Capacity(ready, 4, 16, 63)
        for extra in range(40):
            c = Capacity(ready, 4, 16, 64 + extra)
            self.assertEqual(c.last(0), max(1, min(4, extra // 8)))
        with self.assertRaises(ValueError):
            c.augment(0)
        with self.assertRaises(ValueError):
            c.augment(5)

    def test_early_predecessor_is_not_the_largest_first_batch(self):
        c = Capacity((5, 5, 5, 7, 7, 7, 7), 3, 16, 112)
        self.assertEqual(overlap(c, c.greedy()), 3)
        self.assertLessEqual(overlap(c, c.backward()), 2)
        self.assertEqual(overlap(c, c.augment(2).greedy()), 2)

    def test_limited_lanes_and_shift_prices(self):
        self.assertEqual(pieces(8, 4), 3)
        self.assertEqual(unit(8, 3, 4), (Fraction(2), Fraction(5, 2)))
        self.assertEqual(sharp(8, 4, 3, 3)[-1].fixed, 144)
        self.assertEqual(widths(8, 3, 4)[-1][1], Fraction(5, 2))
        self.assertGreater(widths(8, 2, 4)[-1][0][0], 0)
        for final in (0, 1):
            ref, actual, comparison, ratio = shifted_trial(8, 4, 3, (2, 6), final)
            self.assertLessEqual(ref.total, comparison.total)
            self.assertEqual(actual.fixed, 144)
            self.assertEqual(ratio, Fraction(5, 2))

    def test_sparser_hidden_drop_can_be_harder(self):
        self.assertGreater(hidden(16, 1, 6), hidden(16, 1, 16))
        curve, active, maximum = envelope(16, 1)
        self.assertLess(active, 16)
        self.assertEqual(curve[active - 1], maximum)

    def test_pinned_price_panel(self):
        report = replay(ROOT, full=False)
        self.assertEqual(
            report["ordered_sha256"],
            "99fd9cd98153e2920e4c1defb9511a4a8a9141876cf2fd39d792352e3e530985",
        )
        self.assertEqual(sum(report["records"].values()), 19460)
        self.assertEqual(sum(report["direct_bills"].values()), 34290)

    def test_independent_count_excludes_the_one_posting_shift(self):
        table = derive()
        self.assertEqual(table["status"]["open"], 780)
        formal = table["composition_counts"]["formal"]
        self.assertEqual((formal["cells"], formal["below"]), (66, 59180))
        self.assertEqual(table["composition_counts"]["residual"]["below"], 4954)
        self.assertEqual(table["composition_counts"]["frozen"]["below"], 0)
