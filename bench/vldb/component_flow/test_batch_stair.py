"""Check unequal waiting lengths, every retained prefix and the small-scale costs."""

import unittest

from .batch_stair import LENGTHS, margin, replies
from .batch_stair_receipts import replay


class StairTests(unittest.TestCase):
    def test_equal_lengths_expose_both_signs_of_the_obstruction(self):
        first, second, low, high = LENGTHS
        for case in (first, second):
            self.assertEqual(min(margin(*case, s) for s in range(14)), 0)
        self.assertLess(margin(*low, 3), 0)
        self.assertLess(margin(*high, 4), 0)
        self.assertEqual(margin(*first, 13), 2)

    def test_crossing_empties_and_both_stops(self):
        words = set(replies())
        self.assertEqual(len(words), 2353)
        self.assertIn((4, 0, 0, 0, (), 0), words)
        self.assertIn((3, 4, 13, 0, (), 0), words)
        self.assertIn((2, 3, 11, 4, (2, 1), 1), words)

    def test_finite_ledger_and_ordered_bytes(self):
        report = replay(full=False)
        self.assertEqual(
            report["ordered_sha256"],
            "fa2c5e4d3cbaa6b45bc72410f6d980a8e209207b5d88b2b2ae61fb2ed5a8c026",
        )
        self.assertEqual(report["exact"], dict(old=2175, new=1))
        self.assertEqual(report["records"]["scan"], 7059)
        small = report["finite_by_q"]["1"]
        self.assertEqual(small["below_limit"], 2353)
        self.assertEqual(small["distinct_histories"], 22741)
        self.assertEqual(small["costlier"], 1507)
