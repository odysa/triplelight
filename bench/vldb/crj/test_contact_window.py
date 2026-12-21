"""Replay the lifetime and deferred-ownership controls and reject corrupt receipts."""

from collections import Counter, defaultdict
from pathlib import Path
import unittest

import contact_admission as order
import contact_demo as demo
import contact_interleave as adjacent
import contact_window as window
from contact_window_report import receipt
import contact_yago_timing as timing
from test_contact_rent import explicit

ROOT = Path(__file__).resolve().parents[2] / "results/crj-contact/window"


class FamilyTests(unittest.TestCase):
    def test_positive_paths_ignore_order_markers(self):
        small = [k for k in order.EXTRA if k.endswith("-192")]
        self.assertEqual(len(small), 4)
        for label in small:
            with self.subTest(label=label):
                self.assertEqual(explicit(label), demo.expected(label))
                self.assertGreater(demo.shape_bounds(label), 0)
                initial = next(iter(demo.graph(label)))
                self.assertEqual(initial, "<urn:order> <urn:contains> <urn:i000001> .")

    def test_full_order_and_mirrored_controls(self):
        cases = len(order.CASES) + 1
        self.assertEqual((cases, len(order.ARMS)), (20, 8))
        self.assertEqual(2 * sum(len(list(order.PANEL.panels(k))) for k in order.CASES), 1280)
        groups = defaultdict(lambda: ([], []))
        for block, mode, sweep, half, plan in timing.order(window.ARMS):
            groups[block, mode, sweep][half].append(plan)
        self.assertEqual(len(groups), 8)
        for first, second in groups.values():
            self.assertCountEqual(first, window.ARMS)
            self.assertEqual(first, list(reversed(second)))

    def test_original_success_streams(self):
        old = window.previous()
        self.assertEqual(len(old), 178)
        self.assertEqual(
            set(old), {(label, side) for label, _ in old for side in ("row", "column")}
        )
        self.assertNotIn(("subClassOf-out-out", "row"), window.previous(("degrees",)))
        self.assertIn(("subClassOf-out-out", "row"), old)


class ArchiveTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ledger = receipt(ROOT, "ledger")
        cls.degrees = receipt(ROOT, "degrees")
        cls.grid = receipt(ROOT, "grid")

    def test_validation_sequence_with_explicit_label_list(self):
        data = receipt(ROOT, "validation")
        observed = order.verify(data, list(order.SMOKE))
        self.assertEqual(observed["matched"], {"/".join(["ok"] * 8): 32})
        with self.assertRaisesRegex(ValueError, "missing or reordered base"):
            order.verify(data)

    def test_degree_and_diagnostic_streams(self):
        initial = window.verify(self.ledger)
        pressure = window.verify(self.degrees, self.ledger)
        warm = timing.verify(receipt(ROOT, "times"), self.ledger, window.PANEL)
        self.assertEqual(initial, {"ok": 3640, "memory_limit": 40})
        self.assertEqual(pressure, {"ok": 280, "memory_limit": 40})
        self.assertEqual(warm, {"ok": 19440})
        bad = dict(self.degrees, rows=self.degrees["rows"][1:])
        with self.assertRaisesRegex(ValueError, "omitted"):
            window.verify(bad, self.ledger)

    def test_degree_pressure_and_previous_retry_stream(self):
        passed = Counter(r["plan"] for r in self.degrees["rows"] if r["status"] == "ok")
        self.assertEqual([passed[arm] for arm in window.ARMS], [48, 48, 56, 64, 64])
        old = window.previous(("retry",))
        expected = {
            "subClassOf-out-out": (99417144, 7103362, 165228),
            "subClassOf-out-in": (76292976, 7394258, 294535),
        }
        seen = Counter()
        for r in self.degrees["rows"]:
            key = r["name"]
            if key in expected and r["sweep"] == "row" and r["plan"] == "contact-compact":
                (d,) = r["dispatch_path"]
                self.assertEqual(window.stream(d), old[key, "row"])
                self.assertEqual((d["peak_bytes"], d["events"], d["pairs"]), expected[key])
                seen[key] += 1
        self.assertEqual(seen, {name: 4 for name in expected})

    def test_adjacent_pair_balance_and_exact_order(self):
        data = receipt(ROOT, "paired")
        counts = adjacent.verify(data, self.ledger)
        self.assertEqual(sum(counts.values()), 15552)
        order = defaultdict(list)
        for block in (0, 1):
            for ref, warm, _, index in adjacent.schedule(self.ledger["meta"]["requests"], block):
                if not warm:
                    order[ref["name"], block].append(index)
        self.assertEqual(len(order), 162)
        for (label, block), indices in order.items():
            self.assertIn(indices, ([0, 1, 1, 0], [1, 0, 0, 1]))
            self.assertEqual(order[label, 1 - block], [1 - i for i in indices])
        old = data["rows"]
        with self.assertRaisesRegex(ValueError, "pair order"):
            adjacent.verify(dict(data, rows=[old[1], old[0], *old[2:]]), self.ledger)

    def test_resume_charge_and_saved_digest(self):
        row = next(
            r
            for r in self.ledger["rows"]
            if r["status"] == "ok"
            and r["plan"] == "contact-recover"
            and r["factor_path"]
            and r["dispatch_path"][0]["window_resumed"]
        )
        (d,), (f,) = row["dispatch_path"], row["factor_path"]
        for field in ("factor_request", "window_bytes", "window_declined", "window_resumed"):
            with self.subTest(field=field):
                with self.assertRaises(ValueError):
                    window.accounting(d | {field: 10**14}, f)
        expected = window.previous()[row["name"], row["sweep"]]
        self.assertEqual(window.stream(d), expected)
        for field in ("demand_sha256", "seeks", "contact_future_pairs", "contact_reverse_pairs"):
            with self.subTest(field=field):
                self.assertNotEqual(window.stream(d | {field: None}), expected)

    def test_ledger_transfer_and_denial_mutations(self):
        row = next(
            r
            for r in self.grid["rows"]
            if r["status"] == "ok"
            and r["name"] == "order-evict-192"
            and r["arm"] == "contact-restore"
            and r["sweep"] == "row"
        )
        (d,) = row["dispatch"]
        self.assertEqual(d["history_retired"], 1)
        self.assertEqual(d["rent_state"], "upgrade")
        for field, value in (
            ("history_bytes", 0),
            ("history_nominations", 0),
            ("history_assignments", 192),
            ("history_promotions", 10**12),
            ("history_limited", True),
            ("rent_request", 0),
            ("rent_calls", 0),
            ("rent_refund", 0),
        ):
            with self.subTest(field=field):
                with self.assertRaises(ValueError):
                    order.ledger(d | {field: value}, 192, 192)
        with self.assertRaisesRegex(ValueError, "nomination lost"):
            order.interference(row["name"], d | {"history_retired": 0})

    def test_order_panel_and_unfunded_outcomes(self):
        observed = order.verify(self.grid)
        self.assertEqual(observed["attempts"], 1280)
        self.assertEqual(sum(observed["matched"].values()), 160)
        self.assertEqual(
            [observed["statuses"][arm].get("timeout", 0) for arm in order.ARMS],
            [32, 0, 4, 4, 4, 0, 0, 0],
        )
        projected = Counter(
            (d["events"], d["project_gap"], d["project_shared"])
            for r in self.grid["rows"]
            if r["status"] == "ok" and r["frame"] == "project-carry"
            for d in r["dispatch"]
        )
        self.assertEqual(projected, {(196604, 126, 126): 64})


if __name__ == "__main__":
    unittest.main()
