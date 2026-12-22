"""Regression tests for the exact three prices and distinct feasible ties."""
from copy import deepcopy
import unittest

from reset_coupled_check import ROOT, check, load, validate


class CoupledReceipts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = load(ROOT/"coupled.json")
        cls.bounds = check()

    def test_integer_proof(self):
        self.assertEqual(self.bounds, {"0": [5573908]*2, "64": [3788250]*2, "256": [1093]*2})
        self.assertEqual(self.doc["allowance"], 64)
        for tag, row in zip(("common", "fewest"), self.doc["probes"], strict=True):
            self.assertEqual(row["mode"], tag)
            self.assertEqual((row["g"], row["score"]), (80, -325799793))
            self.assertEqual(-86*3788251-row["score"], 2*80*64-33)
            self.assertEqual(row["ceiling"], 1)

    def test_distinct_positions_do_change_individual_losses(self):
        old = load(ROOT/"integer.json")
        previous, current = old["conditional"]["actual"], self.doc["outer"]["actual"]
        self.assertNotEqual(previous["mask"], current["mask"])
        self.assertEqual(previous["bill"], current["bill"])
        self.assertEqual(previous["costs"]["worst"], current["costs"]["worst"])
        self.assertEqual(current["costs"]["worst"], -3)
        self.assertEqual((previous["costs"]["adverse"], current["costs"]["adverse"]),
                         (1979, 1981))
        self.assertEqual(old["outer"]["actual"]["costs"]["worst"], 1)

    def test_changed_witness_or_credit(self):
        for key in ("score", "ceiling", "saved", "worst", "weight", "lowest", "g"):
            changed = deepcopy(self.doc)
            changed["probes"][0][key] += 1
            with self.assertRaises(ValueError):
                validate(changed)
        changed = deepcopy(self.doc)
        changed["probes"].pop()
        with self.assertRaises(ValueError):
            validate(changed)

    def test_bad_reconstruction(self):
        for key in ("candidate", "steps", "credit", "remaining", "kept"):
            changed = deepcopy(self.doc)
            changed["outer"][key] += 1
            with self.assertRaises(ValueError):
                validate(changed)


if __name__ == "__main__":
    unittest.main()
