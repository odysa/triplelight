"""Collective rank coverage and exact answers over a finite reduced model."""
import unittest

from packed_progressive import exhaustive, required


class Progressive(unittest.TestCase):
    def test_every_two_demand_trace_on_six_ids(self):
        self.assertEqual(exhaustive(), {
            "domain": 6, "frame": 3, "word": 2, "cases": 1548288,
            "repeated_owner_cases": 1414464, "shared_word_layouts": 64,
            "strict_vs_scan_and_reread": 126168, "visits_saved": 1822490,
        })

    def test_a_wide_word_can_admit_an_undemanded_interior_rank(self):
        with self.assertRaisesRegex(ValueError, "interior"):
            required(0b10001, [1, 3, 5], 5, 8)
