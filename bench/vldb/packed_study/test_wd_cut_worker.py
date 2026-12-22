"""Public controls for the mixed-cut audit on six previously published journals."""
import unittest

from wd_cut_worker import controls, trials


class Control(unittest.TestCase):
    def test_all_physical_controls(self):
        seen = rows = intervals = 0
        for name, source, result in controls():
            seen += 1
            rows += sum(source["masks"].values())
            intervals += result["active"]["keys"]
            self.assertEqual(len(result["fixed"]), 7)
            for (arm, price), item in zip(trials(), result["plans"], strict=True):
                self.assertEqual((arm, price.batch), (item["arm"], item["batch"]))
                self.assertEqual(item["local_cost"], item["optimum_cost"])
                self.assertEqual(item["work"]["saving"], 0)
                self.assertLessEqual(item["work"]["reverse_peak"], price.bound)
            if name == "synthetic-v5":
                self.assertEqual(result["active"]["ranks"], 3074)
                self.assertEqual(max(r["work"]["forward_peak"] for r in result["plans"]), 2)
            else:
                self.assertEqual(result["active"]["ranks"], 0)
        self.assertEqual((seen, rows, intervals), (6, 17696, 3))


if __name__ == "__main__":
    unittest.main()
