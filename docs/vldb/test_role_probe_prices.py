"""Thresholds at equality, zero and on either side of a nonintegral crossing."""

from fractions import Fraction
import itertools
import unittest

from .role_probe_prices import envelope, profile


class Prices(unittest.TestCase):
    def test_cut_is_necessary_and_sufficient(self):
        for a, b in itertools.product(range(4), repeat=2):
            row = dict(
                dynamic=(4, 0),
                finger=(5, 0),
                clipped=(3, 0),
                safe=(a, 7),
                aligned=(b, 5),
            )
            p = envelope(row)
            self.assertGreaterEqual(p, 0)

            def price(x):
                return min(n + x * y for n, y in row.values())

            self.assertEqual(price(p), 3)
            self.assertEqual(price(p + 1), 3)
            if p:
                self.assertLess(price(p / 2), 3)

    def test_oracle_may_choose_a_different_plan_per_request(self):
        a = dict(dynamic=(14, 0), finger=(7, 0), clipped=(5, 0), safe=(3, 11))
        b = dict(dynamic=(7, 0), finger=(3, 0), clipped=(6, 0), safe=(4, 8))
        self.assertEqual(envelope(a), Fraction(2, 11))
        summary = profile([a, b])
        self.assertEqual(summary["largest_break_even"], "2/11")
        self.assertEqual(summary["table_free_optimal"], 1)
        self.assertEqual(summary["minimum_comparisons"], 6)
        self.assertEqual(summary["minimum_without_table"], 8)
