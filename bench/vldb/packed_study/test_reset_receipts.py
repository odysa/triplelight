"""Validate dual witnesses and reject claims stronger than the recovered price."""
from copy import deepcopy
import unittest

from reset_check import ROOT, check, load, validate


class ResetReceipts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = load(ROOT/"reset.json")
        cls.brackets = check()

    def test_primal_below_dual(self):
        self.assertEqual(set(self.brackets), {"0", "64", "256"})
        for c, (low, high) in self.brackets.items():
            row = self.data["priced"][c]
            b = row["price"]["b"]
            self.assertLessEqual(low, high)
            self.assertLessEqual(high, (-row["minimax"])//b)
        self.assertLessEqual(self.brackets["0"][1]-self.brackets["0"][0], 88)

    def test_price_effect(self):
        row = self.data["priced"]["64"]
        self.assertEqual(row["separate"]-row["minimax"], row["price"]["a"]*64)
        self.assertEqual(self.brackets["64"], [3788203, 3788310])
        self.assertEqual(self.data["positive"]["minimax"], -111)
        self.assertEqual(self.brackets["256"], [1093, 1093])

    def test_changed_price_or_limit(self):
        for field in ("coupled", "inactive", "fixed", "upper"):
            sample = deepcopy(self.data)
            sample["priced"]["64"][field] += 1
            with self.assertRaises(ValueError):
                validate(sample)
        sample = deepcopy(self.data)
        sample["priced"]["0"]["work"]["reverse_peak"] = 2
        with self.assertRaises(ValueError):
            validate(sample)
        sample = deepcopy(self.data)
        sample["positive"]["excluded"] = not sample["positive"]["excluded"]
        with self.assertRaises(ValueError):
            validate(sample)

    def test_charge_must_survive_resets(self):
        sample = deepcopy(self.data)
        active = next(r for r in sample["priced"].values() if "witness" in r)
        active["witness"]["costs"]["worst"] = 1
        with self.assertRaises(ValueError):
            validate(sample)


if __name__ == "__main__":
    unittest.main()
