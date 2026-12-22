"""Price the scalar policy and retain contravening controls."""

import unittest
from fractions import Fraction

from .batch_padding import policy
from .batch_scalar import TARGET, geometry, inspect, replies
from .batch_scalar_cases import paired
from .batch_scalar_receipts import replay


class ScalarTests(unittest.TestCase):
    def test_crossings_and_both_receivers(self):
        for h in range(6, 17):
            d = h - 3
            shapes = [s for _, s, _ in geometry(h, d) if len(s) > 3]
            self.assertEqual(shapes, [(1, 1, d, 1)])
            self.assertEqual(inspect(shapes[0], 1, h)[1], TARGET)
            self.assertEqual(inspect((1, d + 1, 1), None, h)[1], Fraction(19, 9))
            self.assertEqual(replies(h, d)[0], TARGET)

    def test_original_second_width_does_not_match_saturation(self):
        for width in (2, 4):
            b, _, intended, *_ = paired(6, 2, 3, 2, True, width)
            self.assertEqual(intended == policy(b, 3, 1), width == 4)

    def test_prior_attempts_ties_and_adverse_extension(self):
        report = replay(full=False)
        self.assertEqual(
            report["ordered_sha256"],
            "88e7d75e7003197bd3ef24acba99e6dac5cd0d64265e7e748efb67fe85d32a86",
        )
        self.assertEqual(report["minimax"], dict(prior=2164, new=11, open=1))
        self.assertEqual(report["checks"]["bills"], 51480)
        self.assertEqual(report["checks"]["direct_bills"], 896)
        effects = report["scalar_vs_saturation"]
        self.assertEqual(effects["k2/forced/scalar"]["tied"], 20)
        self.assertEqual(effects["k2/coupled/saturation"]["lower"], 22)
        self.assertEqual(effects["k2/coupled/scalar"]["higher"], 22)
        failure, = report["failed_extrapolations"]
        self.assertEqual(failure["key"], [4, 3, 2, 16, False, "scalar"])
        self.assertGreater(Fraction(failure["actual"], failure["optimum"]), Fraction(13, 6))
