"""Verify the tiered reader registration, physical controls and empty fallbacks."""

import unittest

import full_packet as full
import full_tables
import panel
import receipts
from test_full_packet import attempt, registration


def panel_doc():
    doc = registration(scans=False)
    plan = doc["plan"]
    plan["arms"] = full.TIERED.copy()
    plan["options"] = {name: list(panel.recipe(name)) for name in plan["arms"]}
    for trial, slot, arm in receipts.schedule(plan):
        if not arm.startswith("D-tier"):
            doc["starts"].append(attempt(plan, (trial, slot, arm)))
            continue
        # Synthetic equal-price directories. A fine search can admit just
        # the same coarse run. Keep its wire digest fixed across both arms.
        start = attempt(plan, (trial, slot, "D-lists"))
        start["arm"] = arm
        for phase in ("build", "proof", "time"):
            start[phase]["log"][0]["engine"] = arm
        proof = start["proof"]["log"][1:]
        anchor = proof[0]["extra"]["lists"][0]["po"]
        for i, q in enumerate(full.packet("target")["queries"]):
            row = proof[i]
            if i:
                del row["extra"]["lists"]
            if arm != "D-tier-meet":
                continue
            op, args = next(iter(q.items()))
            if op not in ("intersect", "intersect_count") or any(k[0] not in (3, 5) for k in args):
                continue
            meter = row["extra"]["reverse"]
            for order, x, y in args:
                meter["lookups"] += 1
                meter["comparisons"] += 1
                if ([x, y] if order == 3 else [y, x]) != anchor:
                    break
                meter["hits"] += 1
        doc["starts"].append(start)
    return doc


class Tiered(unittest.TestCase):
    def test_shared_image_and_counter_replay(self):
        doc = panel_doc()
        report = full.audit(doc)
        self.assertEqual(len(report["events"]), 5 * 697 * 3)
        self.assertEqual(len(report["slots"]), 10 * 697 * 2)
        last = doc["starts"][-1]
        last["image"]["sha256"] = "9" * 64
        with self.assertRaisesRegex(ValueError, "different join-control images"):
            full.audit(doc)

    def test_wrong_directory_and_join_work(self):
        doc = panel_doc()
        proof = doc["starts"][-1]["proof"]["log"][1:]
        proof[1]["extra"]["lists"] = []
        with self.assertRaisesRegex(ValueError, "directory emitted once"):
            full.audit(doc)
        del proof[1]["extra"]["lists"]
        proof[0]["extra"]["reverse"]["hits"] += 1
        with self.assertRaisesRegex(ValueError, "tiered work"):
            full.audit(doc)

    def test_strict_slowdown_gate_never_ignores_unresolved_clocks(self):
        def pair(amount):
            return dict(result="slower", label="p", ns=amount, control_ns=200_000,
                        slowdown=amount / 200_000, extra_ns=amount - 200_000)

        self.assertTrue(full_tables.paired_totals({}, [pair(300_000)])["all_within_1_5"])
        report = full_tables.paired_totals({}, [pair(300_001), pair(300_000)])
        self.assertFalse(report["all_within_1_5"])
        self.assertEqual(report["resolved_over_1_5"], 1)
        self.assertEqual(report["resolved_over_1_5_and_100us"], 1)
        unresolved = dict(result="unresolved", extra_ns=None)
        report = full_tables.paired_totals({}, [pair(300_000), unresolved])
        self.assertIsNone(report["all_within_1_5"])

    def test_one_sided_admission_retains_failed_probe(self):
        keys = {(7, 4): {}}
        q = {"intersect_count": [[5, 4, 7], [3, 7, 1]]}
        meter = dict(block_headers=0, opened_blocks=0, fence_probes=0, lookups=2, hits=1, comparisons=2)
        row = dict(extra=dict(reverse=meter), read_bytes=32)
        receipts.tier_work("D-tier-meet", row, keys, {"queries": [q]}, 0)
        row["read_bytes"] = 16
        with self.assertRaisesRegex(ValueError, "tiered work"):
            receipts.tier_work("D-tier-meet", row, keys, {"queries": [q]}, 0)
        q["intersect_count"].reverse()
        meter.update(lookups=1, comparisons=1, hits=0)
        receipts.tier_work("D-tier-meet", row, keys, {"queries": [q]}, 0)
        meter.update(lookups=0, comparisons=0)
        receipts.tier_work("D-tier-meet", row, {}, {"queries": [q]}, 0)
