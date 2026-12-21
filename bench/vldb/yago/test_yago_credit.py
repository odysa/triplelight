"""Verify the credited count and both simultaneous competitive prices from public receipts."""
from fractions import Fraction
import json
import unittest

from yago_anchor import index
from yago_credit import PAID, RATES, schedules
from yago_credit_report import report, validate
from yago_family import read
from oracle.credit_bound import SIZES, oblivious, stress

ROOT = PAID.parent / "system-yago-v4"


class CreditPrices(unittest.TestCase):
    def test_complete_ledger_and_losses(self):
        data = report(ROOT)
        self.assertEqual(data, read(ROOT / "summary.json"))
        total = data["aggregate"]
        self.assertEqual((total["cases"], total["cuts"]), (56, 108))
        self.assertEqual((total["fixed_only"]["cost"], total["credit"], total["shared"]),
                         (143600, 110394, 104879))
        self.assertEqual(len(list(schedules())), 17)
        self.assertEqual(total["runs"]["1"]["matched"]["losses"], 28)
        self.assertEqual(data["regression_events"]["1-matched"]["sibling-27"], 20)
        self.assertEqual(data["regression_events"]["simultaneous-matched"]["sibling-27"], 22)

    def test_price_corruption(self):
        key = "sibling-33"
        row = index(ROOT / "credit.jsonl")[key]
        old = index(PAID / "profiles.jsonl")[key]
        self.assertEqual([opt["cost"] for opt in row["prices"]], [2337, 2336, 11])
        self.assertEqual(row["runs"]["1"]["matched"]["work"], 31)
        row["prices"][-1]["reverse"][0] += 1
        with self.assertRaisesRegex(ValueError, "allocation"):
            validate(row, old)

    def test_finite_hidden_instances(self):
        rows = list(map(json.loads, (ROOT / "bound.jsonl").read_bytes().splitlines()))
        self.assertEqual([row["deterministic"]["n"] for row in rows], list(SIZES))
        self.assertEqual(sum(row["deterministic"]["allocations"] for row in rows), 1679)
        self.assertEqual(sum(row["oblivious"]["alternatives"] for row in rows), 279)
        self.assertEqual(rows[0]["oblivious"], oblivious(3))
        self.assertEqual([item["impossible"] for item in rows[-1]["oblivious"]["bounds"]],
                         [False, False, True, True])

    def test_rate_frontier(self):
        rows = read(ROOT / "rates.json")
        self.assertEqual([(r["depth"], Fraction(r["rate"])) for r in rows],
                         [(n, rate) for n in (48, 192) for rate in RATES])
        for row in rows:
            h, rate = row["depth"], Fraction(row["rate"])
            rho, sigma = 2 + rate, 1 + 2 / rate
            self.assertEqual(2 / rho + 1 / sigma, 1)
            self.assertEqual(row["work"], [h * rho, h * rho, h * sigma - 2])
        self.assertEqual(stress(48, Fraction(2, 3)), rows[4])


if __name__ == "__main__":
    unittest.main()
