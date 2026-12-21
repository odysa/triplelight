"""Audit the public native-routing aggregate receipts without the private snapshot."""
import json
from pathlib import Path
import unittest

from audit_pack import STORE
from paired_route import CAP
from paired_scope import HTTP, MANIFEST, RECEIPTS

EVIDENCE = Path(__file__).resolve().parents[2] / "results/wd-native-routing"


class PublicAggregation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.whole = json.loads((EVIDENCE / "whole.json").read_bytes())
        cls.fences = json.loads((EVIDENCE / "fences.json").read_bytes())

    def test_proof_and_negative_coverage(self):
        self.assertEqual(self.whole["proof"], self.fences["proof"])
        self.assertEqual(self.whole["proof"]["store"], STORE)
        for data in (self.whole, self.fences):
            self.assertEqual((data["manifest"], data["cap"]), (MANIFEST, CAP))
        self.assertEqual(self.whole["receipts"], {**RECEIPTS, HTTP[0]: HTTP[1]})
        groups = self.whole["cohorts"]
        self.assertEqual(sum(groups[k]["assigned"] for k in ("outside", "missing", "empty", "nonempty")), 2658)
        n = sum(groups[k]["assigned"] for k in ("missing", "empty", "outside_missing"))
        self.assertEqual(n, self.whole["independently_empty"])
        for row in groups.values():
            for k in ("ids", "http", "jena", "categories"):
                self.assertEqual(sum(row[k].values()), row["assigned"])
            for k in ("ids_jena", "http_jena", "ids_http"):
                self.assertEqual(row[k]["mismatches"], 0)
        for tag in ("missing", "empty", "outside_missing"):
            self.assertEqual(groups[tag]["assigned"], groups[tag]["ids_jena"]["typed_pairs"])

    def test_whole_prices(self):
        self.assertEqual({(r["trimmed"], r["call"]) for r in self.whole["prices"]},
                         {(t, c) for t in (True, False) for c in (0, 64, 256)})
        for row in self.whole["prices"]:
            for group, result in row["groups"].items():
                self.assertEqual(result["queries"], self.whole["cohorts"][group]["assigned"])
                totals = {k: p["total"] for k, p in result["work"].items()}
                for name, cost in result["work"].items():
                    self.assertEqual(cost["payload"] + row["call"] * cost["calls"], totals[name])
                self.assertGreaterEqual(totals["joint"], totals["uncapped"])
                self.assertEqual(result["above_floor"], totals["joint"] - totals["uncapped"])
                for k, changes in result["versus_pos"].items():
                    self.assertEqual(sum(changes[t] for t in ("wins", "ties", "losses")), result["queries"])
                    self.assertEqual(changes["saved"] - changes["lost"], totals["pos"] - totals[k])
                self.assertEqual(result["versus_grouped"]["ties"], result["queries"])

    def test_role_brackets_and_sample(self):
        proof = self.fences["proof"]
        uses = sum(int(k) * n for k, n in self.whole["keys"].items())
        self.assertEqual(len(self.fences["prices"]), 3)
        for row in self.fences["prices"]:
            self.assertEqual(sum(row["peak_frontier"].values()), proof["pos"]["resolved"])
            self.assertEqual(row["sample"]["subjects"], 41033)
            self.assertEqual(row["sample"]["masks"], 9364)
            for name, n in (("distinct", proof["pos"]["resolved"]), ("frequency", uses)):
                group = row[name]
                prices, work = group["price"], group["activity"]
                self.assertEqual(n, group["uses"])
                order = [prices[k] for k in ("uncapped", "exact", "feasible", "striped", "best")]
                self.assertEqual(order, sorted(order))
                self.assertEqual(prices["exact"], work["payload"] + row["call"] * work["calls"])
                self.assertEqual(prices["best"] - prices["exact"], group["versus_whole"]["saved"])
                self.assertEqual(group["versus_whole"]["losses"], 0)
                self.assertLessEqual(work["double_cover"], work["edges"])
