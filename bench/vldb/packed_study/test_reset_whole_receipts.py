"""Regression checks for the cardinality win and the weaker fixed-pattern prices."""
from copy import deepcopy
import unittest

from reset_whole_check import ROOT, check, load, validate


class WholeReceipts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = load(ROOT/"whole.json")
        cls.bounds = check()

    def test_contracted(self):
        old = load(ROOT/"integer.json")
        self.assertEqual(old["zero"]["status"], "transition_limit")
        zero = self.doc["zero"]
        self.assertEqual((zero["before"], zero["items"]), (2047, 135))
        self.assertEqual(zero["steps"], 1342460)
        self.assertEqual(zero["actual"]["costs"]["worst"], -8)
        self.assertEqual(self.bounds["0"], [5573908, 5573908])

    def test_fixed_pattern_is_weaker(self):
        self.assertEqual([p["ceiling"] for p in self.doc["probes"]], [7, 5, 3, 2])
        self.assertEqual(self.doc["allowance"], 66)
        self.assertNotIn("outer", self.doc)
        self.assertEqual(self.bounds["64"], [3788250, 3788277])
        self.assertEqual(self.bounds["256"], [1093, 1093])

    def test_reject_unfunded_packing(self):
        for name in ("before", "kept", "dropped", "remaining", "candidate"):
            changed = deepcopy(self.doc)
            changed["zero"][name] += 1
            with self.assertRaises(ValueError):
                validate(changed)

    def test_reject_optimistic_credit(self):
        for name in ("g", "ceiling", "score", "saved", "weight", "calls"):
            changed = deepcopy(self.doc)
            changed["probes"][-1][name] += 1
            with self.assertRaises(ValueError):
                validate(changed)
        changed = deepcopy(self.doc)
        changed["allowance"] = 64
        with self.assertRaises(ValueError):
            validate(changed)


if __name__ == "__main__":
    unittest.main()
