"""Verify physical calls, raw overlap and both matched run ablations."""
import unittest

from check_donor import paired, work
from check_runs import overhead
import donor_runs as plan
from test_donor import trace


class Runs(unittest.TestCase):
    def test_schedule(self):
        self.assertEqual(len(list(plan.sessions())), 552)
        self.assertEqual(len(plan.traces()), 108)
        for arm, (store, flags) in plan.POLICIES.items():
            if arm.endswith("-run"):
                off = arm.removesuffix("-run")
                controls = plan.controls(plan.POLICIES, arm)
                self.assertIn(off, controls)
                self.assertIn(off + "-carry", controls)
                self.assertEqual(plan.POLICIES[off][0], store)
                self.assertEqual(flags, dict(plan.POLICIES[off][1], TL_PACKED_DONOR="run"))

    def test_avoid_a_call_and_preserve_the_prior_lane_saving(self):
        raw = trace(True, True)
        base = work(trace(False, True), "shared-lane", True)
        carry = work(raw, "shared-lane-carry", True)
        grouped = ["packed_run avoided_calls=1 extra_bytes=0",
                   *raw[:-1], raw[-1].replace("calls=2", "calls=1")]
        run = work(grouped, "shared-lane-run", True)
        for previous, saving in ((base, 100), (carry, 0)):
            stats = paired(previous, run, True, True)
            self.assertEqual(stats["avoided_bytes"], saving)
            self.assertEqual(stats["avoided_calls"], 1)
            self.assertEqual(stats["osp_call_delta"], 1)
            self.assertEqual(stats["changed"], [])
        for field in ("run.calls", "osp.calls", "run.extra_bytes", "access.donor_bytes"):
            bad = run.copy()
            bad[field] += 1
            with self.subTest(field=field), self.assertRaises(ValueError):
                paired(carry, bad, True, True)
        for name in ("shared-lane", "shared-lane-carry", "control-stream-run"):
            with self.assertRaises(ValueError):
                work(grouped, name, True)
        for line in ("packed_run avoided_calls=2 extra_bytes=0",
                     "packed_run avoided_calls=1 extra_bytes=1", "packed_run ignored=1"):
            with self.assertRaises(ValueError):
                work([line, *grouped[1:]], "shared-lane-run", True)

    def test_raw_overlap_without_a_verified_lane(self):
        base = work(trace(False, True), "shared-lane", True)
        raw = trace(False, True)
        run = work(["packed_run avoided_calls=1 extra_bytes=100",
                    raw[0].replace("donor_bytes=400", "donor_bytes=300"),
                    raw[1].replace("calls=2", "calls=1").replace("bytes=464", "bytes=364")],
                   "shared-lane-run", True)
        result = paired(base, run, True, True)
        self.assertEqual(result["avoided_bytes"], 100)
        self.assertEqual(result["avoided_rows"], 0)

    def test_serialize_and_ipc_are_included_once(self):
        samples = [dict(kind="query", mode="ids", panel="p", arm="a", repeat=i, ids_ns=10,
                        wall_ns=10+i, bytes=i*5) for i in range(5)]
        summary = overhead(samples)
        self.assertEqual(summary["p/a/first"]["outside_ns"], 0)
        result = summary["p/a/repeated"]
        self.assertEqual(result["wall_ns"] - result["ids_ns"], result["outside_ns"])
        self.assertEqual(result["outside_ns"], 10)
        self.assertEqual(result["p50_outside_ns"], 2)
        self.assertEqual(result["answer_bytes"], 50)
