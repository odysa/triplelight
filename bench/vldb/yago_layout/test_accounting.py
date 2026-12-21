"""Verify interaction signs and refusal of damaged campaign artifacts."""

from copy import deepcopy
import json
import unittest

from analyze_layout import analyze, interactions, material, unpack
from audit_layout import audit
from layout_grid import MATRIX, PUBLISHED


ROOT = PUBLISHED.with_name("system-yago-v6")


class Accounting(unittest.TestCase):
    def test_positive_savings_and_negative_interaction(self):
        grid = {k: {"bytes": 100 - 5 * ("A" in k) - 4 * ("S" in k) + 2 * ("A" in k and "S" in k)}
                for k in MATRIX}
        values = interactions(grid)
        self.assertEqual({k: v for k, v in values.items() if v}, {"A": 5, "S": 4, "AS": -2})
        self.assertEqual(sum(values.values()), 7)


class Replay(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ledger = unpack(ROOT / "ledger.json.gz")

    def test_summary(self):
        result = analyze(self.ledger)
        self.assertEqual(result, json.loads((ROOT / "summary.json").read_bytes()))
        for group in result["graphs"].values():
            self.assertEqual(group["attempts"], 22)
            self.assertEqual(set(group["effects"]), set("ASTR"))
            self.assertTrue(all(len(row) == 8 for row in group["effects"].values()))

    def test_second_rebuild_has_identical_bytes(self):
        copy = unpack(ROOT / "replica.json.gz")
        self.assertEqual(material(self.ledger), material(copy))
        self.assertEqual(analyze(copy), json.loads((ROOT / "replica.json").read_bytes()))

    def test_changed_v5_price(self):
        damaged = deepcopy(self.ledger)
        damaged["panels"]["compact"]["target"]["intervals"][0][3] -= 1
        with self.assertRaisesRegex(ValueError, "V5 comparator"):
            audit(damaged)

    def test_missing_attempt(self):
        damaged = deepcopy(self.ledger)
        damaged["panels"]["compact"]["builds"].pop()
        with self.assertRaises(ValueError):
            audit(damaged)

    def test_changed_proof_or_manifest(self):
        for name in ("proof", "identity"):
            damaged = deepcopy(self.ledger)
            files = damaged["panels"]["expanded"]["files"].values()
            row = next(f for f in files if f["file"] == "dictionary.unified")
            row[name] = "0" * 64
            with self.assertRaises(ValueError):
                audit(damaged)

    def test_wrong_order_digest(self):
        damaged = deepcopy(self.ledger)
        damaged["panels"]["compact"]["target"]["hashes"]["pos"] = "0" * 64
        with self.assertRaises(ValueError):
            audit(damaged)


if __name__ == "__main__":
    unittest.main()
