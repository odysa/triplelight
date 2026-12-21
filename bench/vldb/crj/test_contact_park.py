"""Partial suffixes, interruption receipts, shared labels and bag multiplicity."""

from collections import Counter
import copy
from itertools import product
from pathlib import Path
from types import SimpleNamespace
import unittest

from bench.vldb.crj.rectangle_proof.rectangle_checks import oracle
from bench.vldb.crj.rectangle_proof.walks import Snapshot
import contact_park as study
import contact_park_model as model
import contact_park_units as units
from contact_park_report import aligned
import contact_park_weighted as weighted
from contact_rent_yago import read

ROOT = Path(__file__).resolve().parents[2] / "results/crj-contact/park"


class Costs(unittest.TestCase):
    def test_small_exact_cuts(self):
        for name, sizes in model.CASES.items():
            widths = [min(sizes)]
            if name == "braid":
                widths.append(24)
            elif name.startswith("cross"):
                widths.extend((12, 16))
            elif name not in ("expire", "release"):
                widths.extend((6, 8))
            for n in widths:
                left, right, edges = model.graph(name, n)
                graph = Snapshot({*left, *right, *(k for edge in edges for k in edge)}, edges)
                a = [(v, i % 3 + 1) for i, v in enumerate(left)]
                b = [(v, j % 5 + 1) for j, v in enumerate(right)]
                count, opt, _ = oracle(graph, a, b, model="meeting")
                self.assertEqual((count, opt), (model.count(name, n), model.optimum(name, n)))

    def test_changing_holes_and_unopened_rows(self):
        for labels in product((None, 1, 3, 7, 9), repeat=4):
            rows = [SimpleNamespace(root=i + 1, first=label) for i, label in enumerate(labels)]
            for order in ((2, 7, 3, 4), (4, 3, 1, 7), (1, 4, 7, 2), (7, 1, 1, 4)):
                for policy in model.PLANS:
                    stats = Counter()
                    trial = model.Inspect(rows, policy, stats)
                    col = SimpleNamespace(root=9, discovered=set())
                    for i, x in enumerate(order):
                        col.discovered.add(x)
                        closed, hole = trial.scan(i, col)
                        self.assertTrue(hole is None or hole >= i)
                        if closed:
                            break
                    self.assertLessEqual(
                        stats["saturation_expired"],
                        stats["saturation_hits"] + stats["park_tentative"],
                    )
                    self.assertLessEqual(stats["saturation_labels"], len(col.discovered) + 1)

    def test_transposition_and_prepayment(self):
        for family, sizes in model.CASES.items():
            for n, column in product(sizes, (False, True)):
                paid = []
                for policy in model.PLANS:
                    d, stats = model.replay(family, n, column, policy)
                    if not column:
                        self.assertEqual(
                            (d["events"], stats["pairs"]),
                            model.formula(family, n, policy == "park"),
                        )
                    self.assertEqual(
                        stats["park_count"], stats["park_resumed"] + stats["park_skipped"]
                    )
                    paid.append(d["paid_sha256"])
                self.assertEqual(*paid)


class Archives(unittest.TestCase):
    def test_all_accepted_and_refused_prefixes(self):
        data = read(ROOT / "units.json.gz")
        self.assertEqual(units.verify(data), {"complete": 304, "refused": 56})
        for field in (
            "park_skipped",
            "park_count",
            "park_released",
            "paid_sha256",
            "demand_sha256",
            "pairs",
        ):
            changed = copy.deepcopy(data)
            d = next(
                r["receipt"]
                for r in changed["runs"]["control"]
                if r["receipt"]["contact_policy"] == "park" and r["receipt"]["fallback"]
            )
            d[field] = "00" * 32 if field.endswith("sha256") else d[field] + 1
            with self.subTest(key=field), self.assertRaises(ValueError):
                units.verify(changed)
        data["runs"]["limited"].pop()
        with self.assertRaisesRegex(ValueError, "missing captures"):
            units.verify(data)

    def test_preserved_bag_and_shared_deadline(self):
        data = read(ROOT / "weighted.json.gz")
        totals = weighted.verify(data)
        self.assertEqual(totals["contact-park"], dict(tiny=28, events=316, shared=4, parked=16))
        for key in ("events", "decisions", "pairs"):
            changed = copy.deepcopy(data)
            changed["plans"]["contact-park"]["deadline"][0]["trace"][key].pop()
            with self.assertRaises(ValueError):
                weighted.verify(changed)
        data["plans"]["contact-mixed"]["deadline"][0]["factors"]["source_weights"][0] += 1
        with self.assertRaises(ValueError):
            weighted.verify(data)


class GraphTests(unittest.TestCase):
    def test_all_panels_and_workers(self):
        for label, cap, attempts in (
            ("classes", None, 1472),
            ("degree-64", 64, 128),
            ("degree-128", 128, 128),
        ):
            data = read(ROOT / (label + ".json.gz"))
            actual = study.verify(data, cap)
            self.assertEqual(sum(actual.values()), attempts)
            self.assertEqual({r["mode"] for r in data["rows"]}, {"ids", "http"})
            if cap is not None:
                self.assertEqual(len(data["usage"]), 8)
                data["usage"][0]["rss_bytes"] += 1
                with self.assertRaisesRegex(ValueError, "RSS"):
                    study.verify(data, cap)

    def test_reversed_order_is_separate(self):
        retry = read(ROOT / "repeat-64.json.gz")
        self.assertEqual(sum(study.verify(retry, 64, panel=study.REVERSED).values()), 128)
        with self.assertRaises(ValueError):
            study.verify(retry, 64)
        reference = read(ROOT / "degree-128.json.gz")
        aligned(reference, retry)
        d = next(r["dispatch_path"][0] for r in retry["rows"] if r["factor_path"])
        d["peak_bytes"] += 1
        with self.assertRaisesRegex(ValueError, "different degree work"):
            aligned(reference, retry)

    def test_missing_or_mutated_graph_work(self):
        data = read(ROOT / "degree-128.json.gz")
        with self.assertRaises(ValueError):
            study.verify(data | {"rows": data["rows"][:-1]}, 128)
        d = next(
            r["dispatch_path"][0]
            for r in data["rows"]
            if r["status"] == "ok" and r["plan"] == "contact-park" and r["factor_path"]
        )
        d["paid_sha256"] = "ff" * 32
        with self.assertRaises(ValueError):
            study.verify(data, 128)


if __name__ == "__main__":
    unittest.main()
