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
    def test_consistent_but_ineligible_directories(self):
        doc = panel_doc()
        for start in doc["starts"][2:]:
            for row in start["proof"]["log"][1:]:
                for item in row["extra"].get("lists", []):
                    item.update(probe_rows=1, probe_read_bytes=1)
        with self.assertRaisesRegex(ValueError, "admission"):
            full.audit(doc)

    def test_posting_eligibility_boundaries(self):
        source = receipts.archived()[0]

        def check(engine, n, *, probe=8192, sample=64, price=None, raw=source):
            if price is None:
                price = 40 + 24 * ((n + 255) // 256)
            item = dict(po=[0, panel.LIMIT], subjects=n, bytes=price, probe_rows=sample, probe_read_bytes=probe)
            receipts.listing(dict(lists=[item]), dict(replicas=price), dict(source=raw), engine)

        for arm, degree in (("D-lists", 781_250), ("D-tier", 1526), ("D-tier-meet", 1526)):
            with self.subTest(arm=arm):
                check(arm, degree)
                check(arm, degree, probe=panel.LIMIT)
                for size, options in (
                    (degree - 1, {}),
                    (degree, dict(sample=63)),
                    (degree, dict(probe=8191)),
                    (degree, dict(price=40 + 24 * ((degree + 255) // 256) - 1)),
                    (degree, dict(price=10 * degree)),
                ):
                    with self.assertRaisesRegex(ValueError, "admission"):
                        check(arm, size, **options)
        # Arbitrary SPO fixtures may contain duplicates. Their raw row
        # count alone cannot disqualify a 256-distinct-subject posting.
        raw = dict(bytes=24 * 100_000)
        check("D-lists", 256, raw=raw)
        # A singleton tail adds a fence with no residual or stride tag.
        wide = 40 + 2 * 24 + 254 * 8
        check("D-lists-wide", 257, price=wide, raw=raw)
        check("D-lists-stride", 257, price=wide + 1, raw=raw)
        with self.assertRaisesRegex(ValueError, "admission"):
            check("D-lists-wide", 257, price=wide - 1, raw=raw)

    def test_no_fixed_image_leaves_budget_unknown(self):
        doc = panel_doc()
        fixed = doc["starts"][1]
        fixed["build"]["resources"].update(status="oom", exit_code=-9)
        fixed["build"]["log"] = []
        for key in ("image", "proof", "time"):
            del fixed[key]
        starts = full.audit(doc)["starts"]
        self.assertEqual(starts[1]["status"], "oom")
        for item in starts[2:]:
            self.assertEqual(item["status"], "ok")
            self.assertIsNone(item["auxiliary_bytes"])
            self.assertIsNone(item["budget_bytes"])

    def test_wrong_admitted_degree_keeps_packet_and_blocks_timing(self):
        doc = panel_doc()
        for start in doc["starts"][2:]:
            proof = start["proof"]["log"][1:]
            # A real wrong directory and its scans agree with each other.
            # The frozen oracle, not another arm, detects this failure.
            proof[0]["extra"]["lists"][0]["subjects"] += 1
            for i in panel.SLOTS:
                proof[i]["rows"] += 1
            del start["time"]
        report = full.audit(doc)
        coverage = report["summary"]["coverage"]
        self.assertEqual(coverage["target/proof"]["verdicts"]["wrong"], 12)
        self.assertEqual(coverage["target/first"]["verdicts"], {"completed": 2 * 697, "blocked": 3 * 697})
        statuses = [row["status"] for row in report["starts"]]
        self.assertEqual(statuses, ["ok", "ok", "wrong", "wrong", "wrong"])
        # An apparently successful scan must still reconcile with the directory.
        doc["starts"][-1]["proof"]["log"][1 + panel.SLOTS[0]]["rows"] -= 1
        with self.assertRaisesRegex(ValueError, "posting length"):
            full.audit(doc)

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

    def test_degree_bytes_on_proven_hits(self):
        keys = {(7, 4): {}, (8, 4): {}}
        left, same, other = [5, 4, 7], [3, 7, 4], [3, 8, 4]
        for query, hits, headers, degree in (
            ({"count": [3, [7, 4]]}, 1, 0, 8),
            ({"seek": [5, [4, 7], panel.LIMIT]}, 1, 0, 8),
            ({"range": [3, [7, 4], 5, 5]}, 1, 0, 0),
            ({"intersect_count": [left, same]}, 2, 0, 8),
            ({"intersect_count": [left, other]}, 2, 2, 16),
            ({"intersect": [left, same]}, 2, 2, 16),
        ):
            with self.subTest(query=query):
                meter = dict(block_headers=headers, opened_blocks=0, fence_probes=0,
                             lookups=hits, hits=hits, comparisons=2 * hits)
                row = dict(extra=dict(reverse=meter), read_bytes=32 * hits + 24 * headers + degree)
                receipts.tier_work("D-tier-meet", row, keys, {"queries": [query]}, 0)
                row["read_bytes"] -= 1
                with self.assertRaisesRegex(ValueError, "tiered work"):
                    receipts.tier_work("D-tier-meet", row, keys, {"queries": [query]}, 0)
