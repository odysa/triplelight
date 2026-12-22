"""Pin both strict caps and the proof excluding any compensating byte win."""
from copy import deepcopy
import unittest

from run_calls_check import ROOT, check, load, validate


class CallsReceipts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = load(ROOT/"run-calls.json")
        cls.limits = check()

    def test_both_caps(self):
        self.assertEqual(self.limits, {262144: [56817, 0], 249802: [45222, 0]})
        a, b = self.data["main"]["caps"]
        self.assertEqual([j-i for i, j in zip(a["base"]["calls"], b["base"]["calls"])],
                         [66, 66])
        self.assertEqual((a["stats"]["joint"], b["stats"]["joint"]), (97416, 12952))

    def test_aggregate_corollary(self):
        for row in self.data["main"]["caps"]:
            info = row["stats"]
            self.assertEqual(info["multiple"], 0)
            self.assertEqual(row["single_calls"], 0)
            self.assertEqual(info["width_win"], 2)
            self.assertEqual(info.get("joint_width", 0), 0)
            self.assertGreater(info["joint"], 0)
            self.assertEqual(info["fresh"], info["may_carry"])

    def test_wrong_geometry(self):
        for key in ("active", "cap", "maximum", "held_extra", "single_calls"):
            changed = deepcopy(self.data)
            changed["main"]["caps"][0][key] += 1
            with self.assertRaises(ValueError):
                validate(changed)

    def test_reject_stronger_call_claim(self):
        changed = deepcopy(self.data)
        changed["main"]["caps"][0]["calls"]["upper"] = 0
        with self.assertRaises(ValueError):
            validate(changed)
        changed = deepcopy(self.data)
        changed["main"]["caps"][1]["stats"]["multiple"] = 1
        with self.assertRaises(ValueError):
            validate(changed)


if __name__ == "__main__":
    unittest.main()
