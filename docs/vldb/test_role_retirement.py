"""Checks on charged records, reverse preflight and the frozen panel denominators."""

from itertools import product
import unittest

from .role_retire_fixture import empty_seed, many_idle
from .role_retire_native import Forecast, audit
from .role_retirement import PAIRED, peaks


class EnvelopeTests(unittest.TestCase):
    def check_family(self, rows, example):
        prices = peaks(rows)
        for r, d in product((False, True), repeat=2):
            policy = ("held", "defer", "retire", "both")[2 * r + d]
            self.assertEqual(prices[policy], example(r, d)[-1])

    def test_idle_after_an_empty_source(self):
        for policy in ("Meeting", "Paired"):
            cost = int(policy == "Meeting")
            rows = [(True, 14 + cost, 2), (False, 17 + cost, 3)]
            self.check_family(rows, lambda r, d: empty_seed(policy, r, d))
            self.assertEqual(peaks(rows, prep=99), dict(
                held=99, retire=99, defer=99, both=99, unopened=1))

    def test_idle_after_disjoint_stars(self):
        for k, policy in product(range(1, 42), PAIRED):
            literal = int(policy == "Meeting")
            high = 2 * k + 10 + (6 + 2 * literal) * k
            forward = 2 + k * (2 + literal)
            end = high - 2 * k - 2 + int(policy == "Early")
            rows = [(True, high, forward)]
            rows.extend((False, end + 3 * i, 3) for i in range(1, k + 1))
            self.check_family(rows, lambda r, d: many_idle(k, policy, r, d))

    def test_bad_costs(self):
        for bad in ([(True, 8, 1)], [(False, 8, 3)], [(True, 8, 4), (False, 8, 4)],
                    [(True, 8, 8), (True, 10, 3)], [(True, 8, 4), (False, 99, 3)]):
            with self.assertRaises(ValueError):
                peaks(bad)

    def test_all_frozen_traces(self):
        self.assertEqual(audit()["summary"], {
            "isolated_peaks": 4884, "one_way": 312, "paired": 468, "rows": 7488,
            "saved_starts": 364, "strict_both_vs_retire": 0,
            "strict_defer": 60, "strict_retire": 468,
        })
        data = Forecast()
        for arm, reverse in (("role", 981998), ("joint", 1104991)):
            for mode in ("Marks", "Stream"):
                values = data.one("10m-adaptive", arm, "Reverse", mode)
                self.assertEqual(max(values), reverse)


if __name__ == "__main__":
    unittest.main()
