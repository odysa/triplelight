"""Aggregate consistency and retained losses from the POS reset envelope."""
from copy import deepcopy
import unittest

from sweep_check import check, validate


class Sweeps(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = check()

    def test_strict_impossibility(self):
        for row in self.result["strict"].values():
            plan = row["selection"]
            self.assertEqual((plan["eligible"], plan["upper"], plan["unresolved"]), (0, 0, 0))
            self.assertEqual(row["bill"], self.result["base"])

    def test_worst_is_worse_than_endpoints(self):
        row = self.result["robust"]["0"]
        self.assertEqual(row["selection"]["saving"], 5_573_844)
        self.assertEqual(row["selection"]["true_upper"]-row["selection"]["saving"], 88)
        self.assertEqual(row["quota"]["costs"]["worst"], -40)
        for key in ("0", "64"):
            costs = self.result["robust"][key]["quota"]["costs"]
            self.assertGreater(costs["worst"], max(costs["separate"], costs["full"]))
            self.assertGreater(costs["adverse"], 0)
            self.assertEqual(self.result["robust"][key]["local"]["costs"]["adverse"], 0)

    def test_reject_misleading_gains(self):
        for field in ("eligible", "upper", "selected"):
            bad = deepcopy(self.result)
            bad["strict"]["both"]["selection"][field] = -1 if field == "eligible" else 1
            with self.assertRaises(ValueError):
                validate(bad)
        for field in ("residue", "saving", "prefix", "safe_upper"):
            bad = deepcopy(self.result)
            bad["robust"]["64"]["selection"][field] = 10**10
            with self.assertRaises(ValueError):
                validate(bad)
        bad = deepcopy(self.result)
        bad["robust"]["0"]["quota"]["costs"]["worst"] = 1
        with self.assertRaises(ValueError):
            validate(bad)


if __name__ == "__main__":
    unittest.main()
