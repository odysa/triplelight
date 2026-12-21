"""Integrity checks for replay, byte accounting and pressure denominators."""

from collections import Counter
import copy
from pathlib import Path
import unittest

import contact_memory as study
import contact_memory_model as model
from contact_memory_report import load, pilot
import contact_memory_units as units
import contact_memory_weighted as weighted

ROOT = Path(__file__).resolve().parents[2] / "results/crj-contact/memory"


class FormulaTests(unittest.TestCase):
    def test_clique_order_matches_unrelated_bfs(self):
        for n in range(2, 24):
            for policy in (False, True):
                analytic = model.clique(n, policy)
                self.assertEqual(analytic, model.replay("saturated", n, 0, False, policy))
                self.assertEqual(analytic[2], 2 * n * n)
            compact, new = model.clique(n, False), model.clique(n, True)
            self.assertEqual(compact[0], new[0])
            if n > 2:
                self.assertNotEqual(compact[1], new[1])

    def test_opening_evidence_separates_payments_from_bulk_decisions(self):
        direct, unindexed = model.opening(38, False), model.opening(38, True)
        self.assertEqual(direct[0], unindexed[0])
        self.assertNotEqual(direct[1], unindexed[1])
        self.assertEqual(direct[2], 82)
        pilot(load(ROOT, "opening-pilot.json"))

    def test_hash_ordered_and_limited_directories(self):
        data = load(ROOT, "units.json.gz")
        self.assertEqual(units.verify(data), {"complete": 228, "refused": 12})
        for key in ("paid_sha256", "demand_sha256"):
            altered = copy.deepcopy(data)
            first = next(
                row["receipt"] for row in altered["runs"]["control"] if row["receipt"]["fallback"]
            )
            first[key] = "01" * 32
            with self.assertRaisesRegex(ValueError, "different order"):
                units.verify(altered)
        full = next(
            r["receipt"]
            for r in data["runs"]["ordered"]
            if r["family"] == "cycles" and r["receipt"]["contact_policy"] == "saturate"
        )
        for key in (
            "reclaim_pending",
            "reclaim_records",
            "reclaim_slots",
            "saturation_misses",
            "saturation_hits",
        ):
            with self.subTest(counter=key), self.assertRaises(ValueError):
                study.accounting(full | {key: 1 << 20}, 16)

    def test_independent_bag_verification_covers_every_plan(self):
        evidence = load(ROOT, "weighted.json.gz")
        totals = weighted.verify(evidence)
        self.assertEqual(len(totals), 5)
        for plan, row in totals.items():
            self.assertEqual(row["cases"], 28)
            self.assertEqual((row["events"], row["optimum"]), (316, 204))
            self.assertEqual(row["saturated"], 6 if plan == "contact-saturate" else 0)
        bad = copy.deepcopy(evidence)
        bad["plans"]["contact-saturate"]["hashes"]["meeting-row.trace"] = "00" * 32
        with self.assertRaisesRegex(ValueError, "full trace"):
            weighted.verify(bad)


class RealTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = {cap: load(ROOT, f"degree-{cap}.json.gz") for cap in study.CAPS}

    def test_profile_and_outcome_denominators(self):
        paid = {}
        for cap, data in self.data.items():
            outcome = study.verify(data, cap, paid)
            self.assertEqual(sum(outcome.values()), 320)
            self.assertEqual(len(data["usage"]), 20)
            arms = Counter(r["plan"] for r in data["rows"])
            self.assertEqual(arms, {k: 64 for k in study.ARMS})
            passed = Counter(r["plan"] for r in data["rows"] if r["status"] == "ok")
            if cap == 64:
                self.assertEqual(outcome, {"ok": 280, "memory_limit": 40})
                self.assertEqual([passed[k] for k in study.ARMS], [48, 56, 48, 64, 64])
            else:
                self.assertEqual(outcome, {"ok": 320})
        self.assertEqual(len(paid), 16)

    def test_missing_work_and_changed_settlement_fail(self):
        old = study.read(study.ORIGINAL / "degrees.json.gz")
        first = next(
            r
            for r in self.data[64]["rows"]
            if r["status"] == "ok"
            and r["plan"] == "contact-saturate"
            and r["dispatch_path"][0]["saturation_columns"] > 0
        )
        for key in ("contact_closed_columns", "saturation_bytes", "contact_redeemed"):
            altered = copy.deepcopy(first)
            altered["dispatch_path"][0][key] += 1
            with self.subTest(field=key), self.assertRaises(ValueError):
                study.contract({"rows": [altered], "meta": self.data[64]["meta"]}, old, {})

    def test_omissions_and_incorrect_resident_units_fail(self):
        original = self.data[128]
        with self.assertRaisesRegex(ValueError, "omitted"):
            study.verify(original | {"rows": original["rows"][:-1]}, 128)
        bad = copy.deepcopy(original["usage"])
        bad[0]["rss_bytes"] *= 1024
        with self.assertRaisesRegex(ValueError, "RSS unit"):
            study.verify(original | {"usage": bad}, 128)
        with self.assertRaisesRegex(ValueError, "execution budget"):
            study.verify(original, 64)

    def test_agreement_requires_same_payment_order(self):
        old = study.read(study.ORIGINAL / "degrees.json.gz")
        bad = copy.deepcopy(self.data[128])
        changed = next(
            r for r in bad["rows"] if r["status"] == "ok" and r["plan"] == "contact-saturate"
        )
        changed["dispatch_path"][0]["paid_sha256"] = "00" * 32
        with self.assertRaisesRegex(ValueError, "changed paid"):
            study.contract(bad, old, {})


if __name__ == "__main__":
    unittest.main()
