"""Pin side-table costs and preserve the adverse call-only witness."""
from copy import deepcopy
import unittest

from run_alias_check import ROOT, check, load, validate_panel, verify


class AliasReceipts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.main = load(ROOT/"run-alias.json")["main"]
        cls.old = load(ROOT/"run-calls.json")["main"]
        cls.values = check()

    def test_exact(self):
        for cap in self.main["caps"]:
            self.assertEqual(cap["counts"], {"free": 419100, "blocked": 1516331})
            self.assertEqual(self.values[cap["cap"]],
                             [463604276, 460251476, 454384076, 967045, 960141, 948059])
            self.assertTrue(all(row["selection"]["active"] == 0 for row in cap["results"]))
            loose, safe = cap["results"][::3]
            self.assertEqual(loose["bill"]["delta_bytes"], [243945807, 72835249606])
            self.assertEqual(safe["bill"]["delta_bytes"], [-47273280, -191082])
            self.assertEqual(safe["bill"]["widths"], [863, 0, 0])
            self.assertEqual(safe["bill"]["donor_calls"], [211456, 863])
        self.assertEqual(self.main["duplicate_directory_bytes"], 78348000)

    def test_bad_demand(self):
        group = self.main["caps"][0]
        altered = deepcopy(group["results"][3])
        altered["bill"]["donor_calls"][0] += 1
        with self.assertRaisesRegex(ValueError, "call or transfer"):
            verify(self.old["caps"][0]["base"], altered, group)

    def test_changed_mixed_price(self):
        altered = deepcopy(self.main)
        altered["caps"][0]["results"][3]["bill"]["delta_bytes"][0] -= 1
        with self.assertRaisesRegex(ValueError, "endpoint"):
            validate_panel(altered, self.old, 1935431)

    def test_missing_metadata(self):
        altered = deepcopy(self.main)
        altered["caps"][0]["results"][2]["selection"]["saving"] += 1
        with self.assertRaisesRegex(ValueError, "bound"):
            validate_panel(altered, self.old, 1935431)
        altered["duplicate_directory_bytes"] = 0
        with self.assertRaisesRegex(ValueError, "source"):
            validate_panel(altered, self.old, 1935431)


if __name__ == "__main__":
    unittest.main()
