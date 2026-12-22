"""Check integral coverage, refusal records and the adverse intermediate reset."""
from copy import deepcopy
import unittest

from reset_integer_check import ROOT, check, load, validate


class IntegerReceipts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = load(ROOT/"integer.json")
        cls.bounds = check()

    def test_preserve_transition_limit(self):
        zero = self.doc["zero"]
        self.assertEqual(zero["status"], "transition_limit")
        self.assertEqual(zero["steps"], 36_948_015)
        self.assertEqual(self.bounds["0"], [5573844, 5573932])
        self.assertEqual(self.bounds["256"], [1093, 1093])
        self.assertNotIn("actual", zero)

    def test_mixed_resets_and_numerators(self):
        self.assertEqual(self.bounds["64"], [3788250, 3788277])
        self.assertEqual(self.doc["conditional"]["actual"]["costs"]["worst"], -3)
        lost = self.doc["outer"]["actual"]["costs"]
        self.assertLess(max(lost["separate"], lost["full"]), 0)
        self.assertEqual(lost["worst"], 1)
        self.assertEqual([r["allowance"] for r in self.doc["probes"]],
                         [99, 81, 72, 68, 66, 75, 134])
        self.assertEqual(self.doc["allowance"], 66)

    def test_wrong_capacity_or_refusal(self):
        for tag, name in (("conditional", "remaining"), ("outer", "candidate"),
                          ("outer", "tape"), ("zero", "steps")):
            copy = deepcopy(self.doc)
            copy[tag][name] += 1
            with self.assertRaises(ValueError):
                validate(copy)
        copy = deepcopy(self.doc)
        copy["zero"]["status"] = "capacity_limit"
        with self.assertRaises(ValueError):
            validate(copy)

    def test_wrong_credit_or_schedule(self):
        for name in ("allowance", "score", "g", "debit", "worst"):
            copy = deepcopy(self.doc)
            copy["probes"][4][name] += 1
            with self.assertRaises(ValueError):
                validate(copy)
        copy = deepcopy(self.doc)
        copy["probes"].pop()
        with self.assertRaises(ValueError):
            validate(copy)


if __name__ == "__main__":
    unittest.main()
