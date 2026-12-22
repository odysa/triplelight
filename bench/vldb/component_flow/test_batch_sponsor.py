"""Test paired reservations and adverse response branches."""

import unittest
from fractions import Fraction

from .batch_sponsor import contingent, frontier, paired, wait
from .batch_sponsor_cases import scans
from .batch_sponsor_receipts import replay


class SponsorTests(unittest.TestCase):
    def test_frontier_commits_before_exposing_new_lists(self):
        h, end = 5, 3
        plain = frontier(h, 0, 0)
        wait_all = frontier(h, end, 0)
        couple_now = frontier(h, end, end + 1)
        self.assertEqual(plain.ready[:2], wait_all.ready[:2])
        self.assertEqual(wait_all.ready[:4], couple_now.ready[:4])
        self.assertNotEqual(wait_all.ready[4], couple_now.ready[4])
        self.assertEqual(couple_now.last(4), 9)
        self.assertEqual(couple_now.last(5), 6)
        self.assertEqual(couple_now.augment(3).last(5), 8)

    def test_saturation_and_two_obstructions(self):
        for k, expected in ((2, Fraction(19, 9)), (3, Fraction(24, 11))):
            target, _, _, floor, replies = contingent(5, k, 3)
            self.assertEqual(target, expected)
            self.assertEqual(floor, expected)
            self.assertTrue(all(below == 0 for _, _, below in replies))
        self.assertEqual(wait(4, 3), Fraction(13, 6))
        self.assertEqual(paired(2, 0, 4, 3), Fraction(11, 5))
        for case in ((4, 3, 2), (6, 2, 3)):
            target, _, _, floor, _ = contingent(*case)
            self.assertLess(floor, target)

    def test_optimum_can_be_cheaper_than_the_witness(self):
        prices = list(scans(5, 2, 3))
        self.assertTrue(any(bill[0].total < bill[1].total for _, _, bill in prices))
        self.assertTrue(any(key[-1] for _, key, _ in prices))

    def test_all_earlier_cells_and_ordered_trace(self):
        report = replay(full=False)
        self.assertEqual(
            report["ordered_sha256"],
            "1db8696700e7379276f5edab22f9932ead406ab562ce0eadda41099b7b73cef9",
        )
        self.assertEqual(report["checks"]["direct_bills"], 3258)
        self.assertEqual(report["minimax"], dict(previous=2140, new=24, open=12))
        self.assertEqual(report["checks"]["weaker_compositions"], 38)
