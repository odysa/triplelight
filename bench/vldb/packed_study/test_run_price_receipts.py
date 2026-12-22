"""Pin the priced ceilings and challenge their accounting checks."""
from copy import deepcopy
import unittest

from run_price_check import check, hull, load, panel_check, ROOT, validate


class PriceReceipts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = load(ROOT/"run-prices.json")
        cls.calls = load(ROOT/"run-calls.json")["main"]
        cls.bounds = check()

    def test_caps(self):
        self.assertEqual(self.bounds, {
            262144: {"0": [5573932, 11076298, 14208480], "64": [3988265, 6718157, 7989173],
                     "256": [445567, 2316767, 2355845]},
            249802: {"0": [5573932, 11076298, 14208480], "64": [3996927, 6742733, 8026037],
                     "256": [464773, 2415071, 2454149]},
        })
        main = self.doc["main"]
        for row in self.bounds.values():
            for scores in row.values():
                self.assertLess(100*max(scores), main["stats"]["displacement"])
        self.assertEqual([u for u, _ in main["zero"]["256"]], [1439, 15555, 15555])

    def test_false_credit(self):
        sample = deepcopy(self.doc["main"])
        sample["caps"][0]["fixed"]["64"] += 1
        with self.assertRaisesRegex(ValueError, "credited ceiling"):
            panel_check(sample, self.calls)

    def test_curve_and_prices(self):
        with self.assertRaisesRegex(ValueError, "envelope"):
            hull([(1, 3), (2, 4), (3, 4)], 10)
        with self.assertRaisesRegex(ValueError, "envelope"):
            hull([(1, 2), (2, 8)], 10)
        sample = deepcopy(self.doc["main"])
        sample["scores"][5][-1] = 0
        with self.assertRaisesRegex(ValueError, "arm order"):
            panel_check(sample, self.calls)
        sample["scores"].pop(5)
        with self.assertRaisesRegex(ValueError, "wrong price"):
            panel_check(sample, self.calls)

    def test_invalid_worker(self):
        sample = deepcopy(self.doc)
        sample["resources"]["peak_rss"] = 121 << 20
        with self.assertRaisesRegex(ValueError, "resource"):
            validate(sample)
        sample["sources"].pop("run_calls.py")
        with self.assertRaisesRegex(ValueError, "unregistered"):
            validate(sample)


if __name__ == "__main__":
    unittest.main()
