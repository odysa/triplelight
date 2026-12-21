"""Reuse is legal at a clipped edge and cannot alter unreported physical work."""
from collections import Counter
import unittest

from check_donor import clipped, work
from check_pairs import contrasts, pointwise, saved_other
from check_prefixes import oracle
from donor_oracle import plan
from donor_pairs import ARMS
from donor_prefixes import POLICIES, add_boundaries, sessions
from donor_theorem import audit, exhaustive
import edge_runs
from test_prefixes import frame


def mixed(memo):
    if memo:
        return ["packed_boundary frames=1 payload_bytes=22 matched_rows=9 frame_rows=256 references=1",
                "packed_access frames=0 payload_bytes=0 matched_rows=0 frame_rows=0 decoded_rows=0 "
                "mask_rows=0 lane_rows=0 gap_frames=0 shared_frames=0 references=0 donor_retries=0 "
                "donor_bytes=0 donor_rows=0 donor_decoded_rows=0",
                "block_cache osp hits=0 misses=1 pread_calls=1 pread_bytes=175 evictions=0"]
    return ["packed_access frames=1 payload_bytes=22 matched_rows=9 frame_rows=256 decoded_rows=256 "
            "mask_rows=0 lane_rows=0 gap_frames=0 shared_frames=0 references=1 donor_retries=0 "
            "donor_bytes=175 donor_rows=512 donor_decoded_rows=512",
            "block_cache osp hits=0 misses=1 pread_calls=2 pread_bytes=350 evictions=0"]


class Boundaries(unittest.TestCase):
    def test_canonical_chains_and_relaxed_counterexample(self):
        self.assertEqual(exhaustive()["checked"], 26172)
        for mixed in (False, True):
            result = audit([6171, 2075, 6171], [not mixed, False])
            self.assertEqual(result["extra_bytes"], 2075 if mixed else 0)
            self.assertEqual(result["requests"], 2)
        with self.assertRaises(ValueError):
            audit([100]*18, [True]*15+[False, False])

    def test_controls(self):
        self.assertEqual(len(list(edge_runs.sessions())), 984)
        self.assertEqual(len(edge_runs.traces()), 216)
        self.assertEqual(len(list(sessions(add_boundaries(POLICIES)))), 18)
        self.assertEqual(len(list(contrasts(add_boundaries(ARMS)))), 20)
        for name, (store, flags) in edge_runs.POLICIES.items():
            if name.endswith("-edge"):
                base = name.removesuffix("-edge")
                self.assertIn(base, edge_runs.controls(edge_runs.POLICIES, name))
                self.assertEqual((store, flags), (edge_runs.POLICIES[base][0],
                                 dict(edge_runs.POLICIES[base][1], TL_PACKED_BOUNDARY="partial")))

    def test_expected_cover_has_no_mixed_donor_retries(self):
        geometry = plan([frame(1, False, False), frame(2), frame(3)])
        partial = dict(frames=2, frame_rows=512, matched_rows=73, A=192, AS=96,
                       references=1, donor_bytes=200)
        run = oracle(geometry, "AS-run-edge", partial)
        self.assertEqual((run["access.donor_bytes"], run["access.donor_rows"]), (300, 3*256))
        self.assertEqual(run["access.donor_decoded_rows"], 0)
        self.assertEqual(run["boundary.references"], 1)
        self.assertEqual(run["boundary.payload_bytes"], 96)
        plain = oracle(geometry, "A-edge", partial)
        self.assertEqual((plain["boundary.payload_bytes"], plain["boundary.references"]), (192, 0))

    def test_per_query_increases_survive_even_if_aggregate_decreases(self):
        raw = {("A-edge", i): Counter({"all.bytes": n}) for i, n in enumerate((1, 4, 8))}
        raw.update({(arm, i): Counter({"all.bytes": 5}) for arm in ("A", "A-cursor") for i in range(3)})
        table = pointwise(raw, {"A-edge": ("A", {})}, range(3))
        self.assertEqual(table["A-edge/A/bytes"],
                         dict(more=1, fewer=2, ties=0, delta=-2, per_query=[-4, -1, 3]))

    def test_clipped_osp_bytes_and_unrelated_reads(self):
        before = work(mixed(False), "combined-words", True)
        after = work(mixed(True), "combined-words-edge", True)
        result = clipped(before, after, True)
        self.assertEqual(result["changed"], [])
        self.assertEqual((result["avoided_bytes"], result["avoided_rows"]), (197, 768))
        for field in ("osp.bytes", "osp.calls", "read.requested_bytes",
                      "access.donor_decoded_rows", "materialized.triple_bytes"):
            bad = after.copy()
            bad[field] += 1
            with self.subTest(field=field), self.assertRaises(ValueError):
                clipped(before, bad, True)
        pos = Counter({"pos.calls": 1, "pos.bytes": 22})
        self.assertFalse(saved_other(pos, Counter(), after))
        pos["pso.calls"] += 1
        self.assertTrue(saved_other(pos, Counter(), after))
        after["access.matched_rows"] += 1
        self.assertEqual(clipped(before, after, True)["changed"], ["access.matched_rows"])

    def test_reject_impossible_credits_and_original_policy(self):
        events = mixed(True)
        for label in ("combined-words", "adaptive-words-edge", "adaptive-reuse-edge"):
            with self.assertRaises(ValueError):
                work(events, label, True)
        for name, replacement in (("matched_rows=9", "matched_rows=256"), ("=22", "=23"),
                                  ("frames=1", "frames=3"), ("references=1", "references=2")):
            with self.subTest(name=name), self.assertRaises(ValueError):
                work([events[0].replace(name, replacement), *events[1:]], "combined-words-edge", True)
