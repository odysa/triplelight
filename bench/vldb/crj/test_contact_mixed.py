"""Witness coverage, weighted reachability, exact cut and interruption checks."""

from collections import Counter
import copy
from itertools import product
from pathlib import Path
from types import SimpleNamespace
import unittest

from bench.vldb.crj.rectangle_proof.rectangle_checks import oracle
from bench.vldb.crj.rectangle_proof.walks import Snapshot
import contact_mixed as study
import contact_mixed_model as model
import contact_mixed_units as units
import contact_mixed_weighted as weighted
from contact_rent_yago import read

ROOT = Path(__file__).resolve().parents[2] / "results/crj-contact/mixed"


class UnitTests(unittest.TestCase):
    def test_closed_form_prices_and_weighted_scalars(self):
        for family, sizes in (
            ("sparse", range(4, 10)),
            ("dense", (5, 7, 9)),
            ("replace", [2]),
            ("expired", [3]),
        ):
            for n in sizes:
                left, right, edges = model.graph(family, n)
                graph = Snapshot({*left, *right, *(k for p in edges for k in p)}, edges)
                a = [(k, i % 3 + 1) for i, k in enumerate(left)]
                b = [(k, i % 5 + 1) for i, k in enumerate(right)]
                count, opt, _ = oracle(graph, a, b, model="meeting")
                goal = sum(v for _, v in a) * sum(v for _, v in b)
                self.assertEqual(count, {"expired": 4, "replace": 3}.get(family, goal))
                self.assertEqual(opt, model.optimum(family, n))

    def test_disappearing_suffix_positions_and_duplicate_labels(self):
        # Reuse a role as a label, a separate label, and the column
        # itself, then expose evidence under four distinct timelines.
        for pattern in product((None, 3, 7, 9), repeat=4):
            rows = [SimpleNamespace(first=f, root=i + 1) for i, f in enumerate(pattern)]
            for plan in ("points", "labels", "mixed"):
                for order in ((4, 3, 2, 1), (2, 7, 3, 4), (7, 3, 4, 2), (1, 4, 7, 2)):
                    stats = Counter()
                    tracker = model.Suffix(rows, plan, stats)
                    col = SimpleNamespace(root=9, discovered=set())
                    for i, v in enumerate(order):
                        col.discovered.add(v)
                        if tracker.covered(i, col):
                            break
                    hits = stats["saturation_hits"]
                    self.assertLessEqual(stats["saturation_expired"], hits)
                    self.assertLessEqual(hits, len(col.discovered))
                    self.assertLessEqual(stats["saturation_labels"], len(col.discovered) + 1)

    def test_every_omitted_weighted_visit_has_an_earlier_witness(self):
        data = read(ROOT / "weighted.json.gz")
        totals = weighted.verify(data)
        self.assertEqual(len(totals), 5)
        for plan, row in totals.items():
            self.assertEqual((row["events"], row["cases"]), (316, 28))
            self.assertEqual(
                row["omitted"], 16 if plan in ("contact-labels", "contact-mixed") else 0
            )
        for key in ("pairs", "events", "decisions"):
            changed = copy.deepcopy(data)
            changed["plans"]["contact-mixed"]["tapes"][0][key].pop()
            with self.subTest(key=key), self.assertRaises(ValueError):
                weighted.verify(changed)
        damaged = copy.deepcopy(data)
        old = damaged["plans"]["contact-trim"]["tapes"][0]
        old["decisions"][2][0] += 1
        with self.assertRaisesRegex(ValueError, "paid omitted"):
            weighted.compare(old, data["plans"]["contact-mixed"]["tapes"][0], False)

    def test_all_payment_streams_and_prefixes(self):
        data = read(ROOT / "units.json.gz")
        self.assertEqual(units.verify(data), {"complete": 217, "refused": 53})
        for key in (
            "paid_sha256",
            "demand_sha256",
            "saturation_hits",
            "saturation_expired",
            "pairs",
        ):
            altered = copy.deepcopy(data)
            record = next(
                row["receipt"]
                for row in altered["runs"]["control"]
                if row["receipt"]["fallback"] and row["receipt"]["contact_policy"] == "mixed"
            )
            record[key] = "ff" * 32 if key.endswith("sha256") else record[key] + 1
            with self.subTest(key=key), self.assertRaises(ValueError):
                units.verify(altered)
        data["runs"]["limited"].pop()
        with self.assertRaisesRegex(ValueError, "missing native"):
            units.verify(data)


class RealTests(unittest.TestCase):
    def test_both_surfaces_and_budgets(self):
        classes = read(ROOT / "classes.json.gz")
        self.assertEqual(study.verify(classes, None), {"ok": 3640, "memory_limit": 40})
        failures = [r["name"] for r in classes["rows"] if r["status"] != "ok"]
        self.assertEqual(failures, ["zone-01-star"] * 40)
        for cap in (128, 64):
            data = read(ROOT / f"degree-{cap}.json.gz")
            self.assertEqual(study.verify(data, cap), {"ok": 320})
            self.assertEqual({r["mode"] for r in data["rows"]}, {"http", "ids"})
            data["usage"][0]["rss_bytes"] += 1
            with self.assertRaisesRegex(ValueError, "RSS"):
                study.verify(data, cap)

    def test_paid_digest_mutation(self):
        data = read(ROOT / "degree-128.json.gz")
        row = next(r for r in data["rows"] if r["plan"] == "contact-mixed" and r["factor_path"])
        row["dispatch_path"][0]["paid_sha256"] = "ff" * 32
        with self.assertRaises(ValueError):
            study.verify(data, 128)


if __name__ == "__main__":
    unittest.main()
