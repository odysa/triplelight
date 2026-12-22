"""Public replay of both attempts and all ten optimality comparisons."""
from copy import deepcopy
from itertools import product
import unittest

from wd_cut_check import ROOT, check, exact, load, refusal, summarize


class Audit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.first = load(ROOT/"cut-attempt.json")
        cls.data = load(ROOT/"cut.json")

    def test_price_endpoints(self):
        report = check(ROOT)
        self.assertEqual(len(report["outcomes"]), 10)
        self.assertEqual(report["prices"]["100"],
                         dict(unpriced=[0, 6827], inline=[6828, None]))
        self.assertEqual(report["prices"]["1000"],
                         dict(unpriced=[0, 21], transfer=[22, 28], heavy=[29, 291],
                              highcall=[292, 473], inline=[474, None]))
        self.assertEqual(report["outcomes"]["heavy_1"], [56000, 56000, 6, 6, 6])

    def test_direct_neighbor_prices(self):
        def contains(interval, c):
            return interval is not None and interval[0] <= c and (interval[1] is None or interval[1] >= c)
        bills = self.data["fixed"]
        for q in (0, 100, 1000):
            table = exact(bills, q)
            samples = {0, 1, 10**10}
            for low, high in table.values():
                samples.update([max(low-1, 0), low, low+1])
                if high is not None:
                    samples.update([high, high+1])
            for c in samples:
                scores = {k: 1000*v["stored"] + q*(v["bytes"][1]+c*v["calls"][1])
                          for k, v in bills.items()}
                for name, amount in scores.items():
                    self.assertEqual(contains(table.get(name), c), amount == min(scores.values()))

    def test_first_failure_must_be_preserved(self):
        for key, value in (("status", "checked"), ("plans", []), ("sources", {})):
            bad = {**self.first, key: value}
            with self.assertRaises(ValueError):
                refusal(bad, self.data)
        bad = deepcopy(self.first)
        bad["fixed"]["heavy"]["calls"][1] += 1
        with self.assertRaises(ValueError):
            refusal(bad, self.data)

    def test_reject_inconsistent_witnesses(self):
        for i, key in product((0, 3, 9), ("reverse_peak", "saving", "tape_bytes", "differences")):
            bad = deepcopy(self.data)
            bad["plans"][i]["work"][key] = 1 << 30
            with self.assertRaises(ValueError):
                summarize(bad)
        bad = deepcopy(self.data)
        bad["fixed"]["unpriced"]["calls"][1] = 0
        with self.assertRaises(ValueError):
            summarize(bad)
        with self.assertRaises(ValueError):
            summarize({**self.data, "plans": self.data["plans"][:-1]})


if __name__ == "__main__":
    unittest.main()
