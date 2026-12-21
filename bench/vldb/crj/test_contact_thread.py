"""Deadline sorting, compact counters, prior event invariance and weighted counts."""

import copy
from pathlib import Path
import unittest

from bench.vldb.crj.rectangle_proof.rectangle_checks import oracle
from bench.vldb.crj.rectangle_proof.walks import Snapshot
import contact_thread as study
import contact_thread_units as units
import contact_thread_weighted as weighted
from contact_rent_yago import read

ROOT = Path(__file__).resolve().parents[2] / "results/crj-contact/thread"


class Weave(unittest.TestCase):
    def test_oracle_and_mixed_creation_order(self):
        for n in (12, 24):
            left, right, edges = units.graph("weave", n)
            graph = Snapshot({*left, *right, *(u for e in edges for u in e)}, edges)
            a = [(x, 1 + i % 3) for i, x in enumerate(left)]
            b = [(x, 1 + i % 5) for i, x in enumerate(right)]
            count, price, _ = oracle(graph, a, b, model="meeting")
            self.assertEqual((count, price), (units.model.count("braid", n), 6 * n + 8))
            paid = set()
            for plan in units.PLANS:
                proof, stats, radix = units.replay("weave", n, False, plan)
                self.assertEqual(
                    (proof["events"], stats["pairs"]), units.costs("weave", n, plan != "mixed")
                )
                paid.add(proof["paid_sha256"])
                if plan != "mixed":
                    self.assertEqual(stats["park_count"], 3 * n // 4)
                    self.assertEqual(stats["park_peak"], n // 2 + 1)
                    self.assertEqual(radix["drains"], 2)
                    self.assertGreater(radix["passes"], 0)
                    self.assertEqual(radix["moved"], radix["passes"] * n // 2)
            self.assertEqual(len(paid), 1)

    def test_all_archived_departures_and_refusals(self):
        data = read(ROOT / "units.json.gz")
        totals = units.verify(data)
        self.assertEqual(sum(totals.values()), sum(map(len, data["runs"].values())))
        self.assertGreater(totals["refused"], 0)
        for key in (
            "thread_active",
            "thread_drains",
            "thread_passes",
            "thread_moved",
            "park_bytes",
            "park_resumed",
            "paid_sha256",
            "demand_sha256",
        ):
            changed = copy.deepcopy(data)
            d = next(
                r["receipt"]
                for r in changed["runs"]["control"]
                if r["family"] == "weave"
                and r["receipt"]["contact_policy"] == "thread"
                and not r["column"]
                and r["limit"] is None
            )
            d[key] = "ff" * 32 if isinstance(d[key], str) else d[key] + 1
            with self.subTest(key=key), self.assertRaises(ValueError):
                units.verify(changed)

    def test_cut_before_next_payment(self):
        data = read(ROOT / "units.json.gz")
        d = next(
            r["receipt"]
            for r in data["runs"]["control"]
            if r["receipt"]["contact_policy"] == "thread" and r["receipt"]["fallback"]
        )
        d["events"] -= 1
        with self.assertRaises(ValueError):
            units.verify(data)


class Weighted(unittest.TestCase):
    def test_archived_queries(self):
        data = read(ROOT / "weighted.json.gz")
        self.assertEqual(weighted.verify(data), {p: (28, 4) for p in study.ARMS})
        record = data["plans"]["contact-thread"]["deadline"][0]
        record["factors"]["target_weights"][0] += 1
        with self.assertRaises(ValueError):
            weighted.verify(data)

    def test_real_panels(self):
        for k, cap, total in (
            ("classes", None, 2208),
            ("degree-64", 64, 192),
            ("degree-128", 128, 192),
        ):
            data = read(ROOT / (k + ".json.gz"))
            self.assertEqual(sum(study.verify(data, cap).values()), total)
            d = next(
                r["dispatch_path"][0]
                for r in data["rows"]
                if r["status"] == "ok" and r["factor_path"] and r["plan"] == "contact-thread"
            )
            d["demand_sha256"] = "00" * 32
            with self.assertRaises(ValueError):
                study.verify(data, cap)


if __name__ == "__main__":
    unittest.main()
