"""Reject missing pairs, illegal controls and optimistic read ledgers."""
from collections import defaultdict
import unittest

from check_donor import paired, work
import donor_plan as plan


def trace(carry, physical):
    events = []
    size, rows = (300, 768) if carry else (400, 1024)
    if carry:
        events.append("packed_donor reused=1 avoided_bytes=100 avoided_rows=256")
    events.append("packed_access frames=2 payload_bytes=44 matched_rows=512 frame_rows=512 "
                  "decoded_rows=0 mask_rows=0 lane_rows=512 gap_frames=0 shared_frames=2 "
                  f"references=2 donor_retries=0 donor_bytes={size} donor_rows={rows} "
                  "donor_decoded_rows=0")
    if physical:
        events.append(f"block_cache osp hits=0 misses=0 pread_calls=2 pread_bytes={size+64} evictions=0")
    return events


class Donor(unittest.TestCase):
    def test_matched_interventions_and_mirrored_schedule(self):
        self.assertEqual(len(list(plan.sessions())), 408)
        self.assertEqual(len(plan.traces()), 72)
        groups = defaultdict(list)
        for tag in plan.sessions():
            groups[tag["mode"], tag["query"]].append(tag["arm"])
        for order in groups.values():
            self.assertEqual(order, order[::-1])
            self.assertCountEqual(order[:len(order)//2], plan.POLICIES)
        for base in plan.BASE:
            key = base + "-carry"
            store, settings = plan.POLICIES[base]
            self.assertEqual(plan.POLICIES[key], (store, dict(settings, TL_PACKED_DONOR="carry")))
            self.assertIn(base, plan.controls(plan.POLICIES, key))

    def test_reconcile_only_donor_rows_and_exact_bytes(self):
        for physical in (False, True):
            base = work(trace(False, physical), "shared-lane", physical)
            carry = work(trace(True, physical), "shared-lane-carry", physical)
            result = paired(base, carry, physical)
            self.assertEqual(result["changed"], [])
            self.assertEqual(result["avoided_bytes"], 100)
            self.assertEqual(result["osp_delta"], 100 if physical else None)
            for name in ("access.donor_bytes", "access.donor_rows", "read.requested_bytes",
                         "reuse.bytes", "reuse.rows", *(["osp.bytes"] if physical else [])):
                changed = carry.copy()
                changed[name] += 1
                with self.subTest(name=name), self.assertRaises(ValueError):
                    paired(base, changed, physical)
            carry["access.frame_rows"] -= 1
            self.assertEqual(paired(base, carry, physical)["changed"], ["access.frame_rows"])

    def test_unsupported_source_or_missing_counter_is_rejected(self):
        lines = trace(True, True)
        for bad in (lines[:-1], lines + [lines[-1]], [lines[0].replace("256", "255"), *lines[1:]],
                    [lines[0].replace("100", "0"), *lines[1:]], [lines[0] + "extra", *lines[1:]],
                    [*lines[:-1], lines[-1].replace("364", "299")]):
            with self.assertRaises(ValueError):
                work(bad, "shared-lane-carry", True)
        for arm in ("shared-lane", "control-stream-carry", "adaptive-words-carry"):
            with self.assertRaises(ValueError):
                work(lines, arm, True)
        with self.assertRaises(ValueError):
            work(lines, "shared-lane-carry", False)

    def test_replay_requires_every_worker_and_lists_negative_effects(self):
        from check_donor import check_trace
        rows = []
        answers = {}
        for arm, query in plan.traces():
            for kind in ("trace", "physical"):
                for cycle in (0, 1):
                    answers[query] = [1, "correct"]
                    if plan.POLICIES[arm][0] in {"shared", "combined"}:
                        events = trace(arm.endswith("-carry"), kind == "physical")
                    else:
                        events = trace(False, True)[-1:] if kind == "physical" else []
                    rows.append(dict(kind=kind, group=query, arm=arm, query=query,
                                     cycle=cycle, status="ok", typed=answers[query], events=events))
        report = check_trace(iter(rows), answers)
        self.assertEqual((report["probes"], report["changed_demand"]), (288, []))
        self.assertEqual(len(report["paired"]), 144)
        with self.assertRaises(ValueError):
            check_trace(iter(rows[1:]), answers)
        changed = next(r for r in rows if r["arm"].endswith("-carry") and r["kind"] == "physical")
        changed["events"][-1] = changed["events"][-1].replace("hits=0", "hits=1")
        self.assertEqual(len(check_trace(iter(rows), answers)["changed_demand"]), 1)
        changed["status"] = "timeout"
        with self.assertRaises(ValueError):
            check_trace(iter(rows), answers)
