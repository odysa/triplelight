"""Audit the deployment × kernel matrix and diagnostic assertions."""
from collections import defaultdict
import unittest

import gap_plan as plan
from gap_effects import per_query
from check_comparison import check_calls
from check_gap import counters, trace_order
from catalog import catalog


class Gap(unittest.TestCase):
    def test_every_layout_has_a_decode_stream_and_retention_comparison(self):
        self.assertEqual(sum(1 for _ in plan.sessions()), 768)
        self.assertEqual(len(trace_order()), 146)
        self.assertEqual(set(plan.POLICIES), set(plan.PANELS["cross"][1]))
        for name, policies in plan.MATRIX.items():
            self.assertTrue({"off", "decoded", "stream", "reuse"} <= set(policies))
            arm = name + "-reuse"
            controls = plan.controls(plan.PANELS["cross"][1], arm)
            for method in ("off", "decoded", "stream"):
                self.assertIn(name + "-" + method, controls)
        sequence = defaultdict(list)
        for tag in plan.sessions():
            sequence[tag["mode"], tag["panel"], tag["query"]].append(tag["arm"])
        for (_, panel, _), arms in sequence.items():
            self.assertEqual(arms, arms[::-1])
            self.assertCountEqual(arms[:len(arms)//2], plan.PANELS[panel][1])

    def test_multiplicative_contrasts_require_all_matched_arms(self):
        values = {"control-decoded": 1, "control-stream": 3, "shared-decoded": 2, "shared-lane": 6,
                  "adaptive-decoded": 5, "adaptive-words": 15, "combined-decoded": 10, "combined-words": 30}
        result = per_query(values)
        self.assertIsNone(result.pop("local_by_donor_on_combined"))
        self.assertTrue(all(v == 1 for v in result.values()))
        values["combined-words"] = 15
        self.assertEqual(per_query(values)["three_way"], .5)
        del values["shared-lane"]
        self.assertIsNone(per_query(values)["three_way"])

    def test_independent_fixed_leaf_evaluation_includes_real_output(self):
        for n in (1, 13, 59, 60, 61, 1025):
            _, _, texts, answers = catalog(n, True, plan.extra)
            self.assertEqual(len(texts), 48)
            self.assertEqual(answers["38-output"][0], 1 + (n-1)//60)

    def test_uncontrolled_residency_is_never_labeled_cold(self):
        cases = [dict(panel="cross", arm="main", turn=0, mode="ids", query="36-shared")]
        def measurements():
            for i in range(8):
                yield dict(kind="query", ordinal=0, repeat=i, **cases[0], resident_bytes=None,
                           status="ok", start=1, typed=[1, "ok"], bytes=4, id_rows=1,
                           ids_ns=10, wall_ns=20, startup_ns=30)
        opts = dict(schedule=lambda: cases, panels=plan.PANELS, controls=plan.controls)
        report = check_calls(measurements(), {"36-shared": [1, "ok"]}, evict=False, **opts)
        self.assertFalse(any(k.endswith("/cold") for k in report["timings"]))
        self.assertEqual(report["timings"]["cross/ids/main/uncontrolled"]["calls"], 1)

    def test_worker_cannot_claim_a_gap_mask_when_it_was_disabled(self):
        lines = ["packed_gap_mask rows=256 anchors=1 width1=0 width2=1 width3=0 width4=0",
                 "packed_access frames=1 payload_bytes=101 matched_rows=256 frame_rows=256 "
                 "decoded_rows=0 mask_rows=256 lane_rows=0 gap_frames=0 shared_frames=0 "
                 "references=0 donor_retries=0 donor_bytes=0 donor_rows=0 donor_decoded_rows=0"]
        stats = counters(lines, "combined-words")
        self.assertEqual(stats["read.requested_bytes"], 101)
        self.assertEqual(stats["materialized.triple_bytes"], 0)
        for arm in ("adaptive-lane", "control-stream", "shared-lane", "combined-decoded"):
            with self.subTest(arm=arm), self.assertRaises(ValueError):
                counters(lines, arm)

    def test_mixed_donor_work_counts_two_reads_and_both_triple_outputs(self):
        line = ("packed_access frames=1 payload_bytes=22 matched_rows=256 frame_rows=256 "
                "decoded_rows=256 mask_rows=0 lane_rows=0 gap_frames=0 shared_frames=0 "
                "references=1 donor_retries=1 donor_bytes=512 donor_rows=1024 donor_decoded_rows=512")
        stats = counters([line], "combined-lane")
        self.assertEqual(stats["read.requested_bytes"], 534)
        self.assertEqual(stats["materialized.triple_bytes"], 768*24)
        with self.assertRaises(ValueError):
            counters([line], "adaptive-lane")
