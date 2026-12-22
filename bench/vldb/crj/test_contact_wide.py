"""High ordinals, full bag sums, cutoff receipts and wide scheduler costs."""

import copy
from pathlib import Path
import unittest

from bench.vldb.crj.rectangle_proof.rectangle_checks import oracle
from bench.vldb.crj.rectangle_proof.walks import Snapshot
from contact_memory_model import Receipts
import contact_park_model as tiny
from contact_rent_yago import read
import contact_wide as study
import contact_wide_model as model
import contact_wide_units as units
import contact_wide_weighted as weighted

ROOT = Path(__file__).resolve().parents[2] / "results/crj-contact/wide"


class Exact(unittest.TestCase):
    def test_price_and_every_residual_payment_prefix(self):
        for n in range(4, 11):
            for positive in (False, True):
                a, b, e = model.shape(n, positive)
                graph = Snapshot({*a, *b, *(x for edge in e for x in edge)}, e)
                mass = ((1 << 64) - 1) // n
                scalar, opt, _ = oracle(
                    graph,
                    [(s, 1) for s in a],
                    [(t, 1 if t != b[-1] else mass - n + 1) for t in b],
                    model="meeting",
                )
                self.assertEqual((scalar, opt), (model.count(n, positive), 4 * n + 4))
                for cut in (None, *range(2 * n, 6 * n + 4)):
                    proof, stats = tiny.simulate(
                        "scattered", n, False, "park", cut, Receipts(), fixture=(a, b, e)
                    )
                    self.assertEqual(
                        model.replay(n, positive, cut), dict(proof, pairs=stats["pairs"])
                    )

    def test_field_count_limit(self):
        for w in range(17, 24):
            upper = (1 << w) - 1
            self.assertLessEqual(2 * upper, 1 << 24)
            self.assertEqual((((1 << 64) - 1) // upper).bit_length(), 65 - w)
            self.assertEqual(3 * w <= 63, w <= 21)
            self.assertEqual((((1 << 64) - 1) // (1 << (w - 1))).bit_length(), 65 - w)

    def test_no_accepted_product_above_unsigned_limit(self):
        for n in (65535, 65536, 65537):
            total = model.count(n, True)
            self.assertLess(total, 1 << 64)
            self.assertGreaterEqual(total + n, 1 << 64)
        self.assertEqual(model.count(65535, True), (1 << 64) - 1)
        self.assertEqual(model.count(65537, True), (1 << 64) - 1)


class Ledger(unittest.TestCase):
    def test_budgets_and_failed_prefixes(self):
        data = read(ROOT / "units.json.gz")
        totals = units.verify(data)
        self.assertEqual(totals["small"], 816)
        self.assertEqual(totals["first"], 6)
        self.assertEqual(totals["complete"] + totals.get("refused", 0), len(data["boundary"]))
        for key in (
            "thread_bits",
            "thread_drains",
            "park_skipped",
            "paid_sha256",
            "demand_sha256",
            "rows",
        ):
            changed = copy.deepcopy(data)
            d = next(
                r["receipt"]
                for r in changed["boundary"]
                if r["n"] == 65536 and r["cap"] is None and r["receipt"]["contact_policy"] == "wide"
            )
            d[key] = "ff" * 32 if key.endswith("sha256") else d[key] + 1
            with self.subTest(field=key), self.assertRaises(ValueError):
                units.verify(changed)
        data["boundary"].append(data["boundary"][0])
        with self.assertRaisesRegex(ValueError, "duplicate"):
            units.verify(data)

    def test_archived_weighted_queries(self):
        data = read(ROOT / "weighted.json.gz")
        self.assertEqual(weighted.verify(data), {p: (28, 4) for p in study.ARMS})
        data["plans"]["contact-wide"]["deadline"][2]["trace"]["events"].pop()
        with self.assertRaises(ValueError):
            weighted.verify(data)

    def test_same_input_panels(self):
        for name, cap, n in (
            ("classes", None, 1472),
            ("degree-64", 64, 128),
            ("degree-128", 128, 128),
        ):
            data = read(ROOT / (name + ".json.gz"))
            self.assertEqual(sum(study.verify(data, cap).values()), n)
            d = next(
                r["dispatch_path"][0]
                for r in data["rows"]
                if r["status"] == "ok" and r["factor_path"] and r["plan"] == "contact-wide"
            )
            d["paid_sha256"] = "00" * 32
            with self.assertRaises(ValueError):
                study.verify(data, cap)


if __name__ == "__main__":
    unittest.main()
