"""Check the delayed upgrade's graph generators, clocks and decision receipts."""

from collections import Counter, defaultdict
from pathlib import Path
import unittest

import contact_demo as demo
import contact_rent as grid
import contact_rent_edges as broad
from contact_rent_report import receipt
from contact_rent_shapes import FAMILIES
import contact_rent_yago as study
from contact_yago_cases import closure
import contact_yago_timing as timing

ROOT = Path(__file__).resolve().parents[2] / "results/crj-contact/rent"


def explicit(label):
    graph = defaultdict(set)
    left = Counter()
    right = Counter()
    labels = defaultdict(set)
    for text in demo.graph(label):
        s, p, t, _ = text.split()
        if p == "<urn:edge>":
            graph[s].add(t)
        elif p == "<urn:owner>":
            left[s] += 1
        elif p == "<urn:tag>":
            right[s] += 1
        elif p == "<urn:k>":
            labels[t].add(s)
    active = {s: w for s, w in left.items() if s in labels["<urn:A>"]}
    targets = {t: w for t, w in right.items() if t in labels["<urn:B>"]}
    return sum(w * targets.get(t, 0) for s, w in active.items() for t in closure(graph, s))


class GeneratorTests(unittest.TestCase):
    def test_graph_bags_against_direct_closure(self):
        for name in FAMILIES:
            with self.subTest(name=name):
                self.assertEqual(explicit(name), demo.expected(name))

    def test_mirrored_plan_orders(self):
        blocks = defaultdict(dict)
        for block, mode, sweep, half, plan in timing.order(study.ARMS):
            slots = blocks[block, mode, sweep].setdefault(half, [])
            slots.append(plan)
        self.assertEqual(len(blocks), 8)
        for block in blocks.values():
            self.assertCountEqual(block[0], study.ARMS)
            self.assertEqual(block[0], list(reversed(block[1])))

    def test_measured_case_order(self):
        self.assertEqual(len(grid.CASES), 35)
        self.assertEqual(sum(2 * len(list(grid.PANEL.panels(n))) for n in grid.CASES), 1152)


class ReceiptTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.grid = receipt(ROOT, "grid")
        cls.ledger = receipt(ROOT, "ledger")
        cls.times = receipt(ROOT, "times")

    def test_synthetic_success_and_timeout_sets(self):
        result = grid.verify(self.grid)
        self.assertEqual(result["attempts"], 1152)
        self.assertEqual(result["matched"], {"ok/ok/ok/ok": 248, "timeout/ok/ok/ok": 40})
        failures = {r["name"] for r in self.grid["rows"] if r["status"] != "ok"}
        self.assertEqual(
            failures,
            {"billion-" + k for k in ("private", "credit", "shift", "anchor", "alternation")},
        )

    def test_trigger_and_overlap_reservations(self):
        for policy, shape, fields, reason in (
            ("rent", "credit", {"rent_calls": 10**6}, "invalid row"),
            ("rent", "anchor", {"rent_refund": 1}, "ledger"),
            ("rent", "private", {"rent_request": 2048}, "roster"),
            ("forecast", "shift", {"rent_upper": 0}, "forecast"),
        ):
            row = next(
                r
                for r in self.grid["rows"]
                if r["name"] == shape and r["arm"] == "contact-" + policy and r["sweep"] == "row"
            )
            (d,) = row["dispatch"]
            with self.assertRaisesRegex(ValueError, reason):
                grid.accounting(shape, d | fields)

    def test_synthetic_reader_contrast(self):
        projected = [r["dispatch"][0] for r in self.grid["rows"] if r["frame"] == "project-carry"]
        self.assertEqual(len(projected), 32)
        self.assertTrue(
            all(
                (d["events"], d["seeks"], d["frame_advances"]) == (196604, 131326, 65278)
                for d in projected
            )
        )

    def test_degree_products_preserve_all_failed_cells(self):
        data = receipt(ROOT, "degrees")
        self.assertEqual(broad.verify(data), {"ok": 192, "memory_limit": 64})
        stopped = Counter(r["name"] for r in data["rows"] if r["status"] != "ok")
        self.assertEqual(stopped, {"subClassOf-out-out": 32, "subClassOf-out-in": 32})
        cells = {ref["name"]: ref["sources"] * ref["targets"] for ref in data["meta"]["requests"]}
        self.assertEqual(cells["subClassOf-in-out"], 5412080210)
        self.assertEqual(cells["subClassOf-out-in"], 5412080210)
        self.assertEqual(len(broad.selected()), 2)

    def test_repeat_is_exactly_the_failed_attempts(self):
        primary = receipt(ROOT, "degrees")
        retry = receipt(ROOT, "retry")
        self.assertEqual(broad.verify(retry), {"ok": 63, "timeout": 1})

        def key(r):
            return tuple(r[k] for k in ("name", "mode", "sweep", "call", "plan"))

        failed = [key(r) for r in primary["rows"] if r["status"] == "memory_limit"]
        self.assertEqual([key(r) for r in retry["rows"]], failed)
        (late,) = [r for r in retry["rows"] if r["status"] != "ok"]
        self.assertEqual(key(late), ("subClassOf-out-in", "http", "row", 0, "contact-rent"))
        self.assertEqual(late["http_status"], 503)
        self.assertGreaterEqual(late["http_ns"], 5_000_000_000)
        self.assertFalse(late["dispatch_path"])
        with self.assertRaisesRegex(ValueError, "changed 256"):
            broad.verify(dict(retry, meta=retry["meta"] | {"memory_mb": 128}))

    def test_full_yago_scope(self):
        self.assertEqual(study.verify(self.ledger), {"ok": 2912, "memory_limit": 32})
        self.assertEqual(timing.verify(self.times, self.ledger, study.PANEL), {"ok": 15552})
        choices = Counter(
            d["rent_state"]
            for r in self.ledger["rows"]
            for d in r["dispatch_path"]
            if r["mode"] == "ids" and not r["call"] and r["status"] == "ok" and "rent_state" in d
        )
        self.assertEqual(choices, {"retained": 162, "forecast": 76, "small": 86})
        rows = self.ledger["rows"][:-1]
        with self.assertRaisesRegex(ValueError, "omitted"):
            study.verify(dict(self.ledger, rows=rows))


if __name__ == "__main__":
    unittest.main()
