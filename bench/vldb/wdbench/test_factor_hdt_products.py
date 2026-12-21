"""Distinct component checks include zero outputs and products beyond u64."""

import unittest

from factor_hdt_products import contribution, pair


def answered(count, leaves, components=2):
    return dict(status="ok", count=count, counters=dict(leaves=leaves, components=components))


class Components(unittest.TestCase):
    def test_exact_sums_and_products(self):
        for a in (*range(32), (1 << 48) - 1):
            for b in (*range(32), 1 << 50):
                self.assertEqual(pair(a+b, a*b), tuple(sorted((a, b))))
        for bad in ((3, 4), (11, 21), (0, 1)):
            self.assertIsNone(pair(*bad))
        with self.assertRaises(ValueError):
            pair(False, 0)

    def test_thresholds_and_malformed_counts(self):
        crossed = contribution(False, answered(500 * 201, 701))
        self.assertEqual((crossed["checked"], crossed["both_fit_but_product_exceeds"]), (1, 1))
        self.assertEqual(contribution(False, answered(500 * 200, 700))["above_row_limit"], 0)
        self.assertEqual(contribution(False, answered(0, 200_000))["component_exceeds"], 1)
        self.assertEqual(contribution(False, answered(1 << 64, 1 << 33))["above_u64"], 1)
        self.assertEqual(contribution(False, answered(3, 2))["inconsistent_product"], 1)
        self.assertEqual(contribution(True, answered(3, 2, 1))["inconsistent_length"], 1)
        self.assertEqual(contribution(True, answered(3, 2))["unexpected_components"], 1)
        self.assertEqual(contribution(False, dict(status="timeout"))["unavailable"], 1)
