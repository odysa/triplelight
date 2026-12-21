"""Adversarial rank clips, mixed donor retries and bounded replay."""
from collections import Counter
import unittest

from check_donor import work
from check_pairs import contrasts
from donor_oracle import replays
from donor_pairs import ARMS
from donor_prefixes import POLICIES, ranked, sessions
import rank_checks
import rank_theorem
from test_prefixes import frame


class Ranks(unittest.TestCase):
    def test_standalone_chain_bound_and_interior_failure(self):
        result = rank_theorem.exhaustive()
        self.assertEqual(result["intervals"], 159516)
        self.assertEqual(result["whole"], (1, 400))
        self.assertEqual(result["skip_interior"], (2, 400))
        chain = dict(lengths=[200, 100, 500, 400], incoming=False, direct=[False, True, False])
        spans = [dict(tight=[True, False, True], left=True, right=False)]
        reduced, counts = rank_theorem.residual(dict(chains=[chain], spans=spans))
        self.assertEqual(counts, Counter(published=2, reused=1))
        self.assertEqual(reduced["chains"][0]["lengths"], [200, 100, 500])
        chain["incoming"] = True
        with self.assertRaises(ValueError):
            rank_theorem.residual(dict(chains=[chain], spans=spans))

    def test_neither_interior_nor_unverified_rank_can_be_skipped(self):
        frames = [frame(i) for i in range(2, 9)]
        selected = [(i, i in (1, 9)) for i in range(1, 10)]
        found = replays(frames, {2, 3, 5, 7, 8, 9}, selected)
        self.assertEqual(found["published"], 5)
        self.assertEqual(found["plain"]["reused"], 0)
        self.assertEqual(found["edge"]["reused"], 4)
        self.assertEqual(found["edge"]["predicted"]["references"], 3)
        self.assertEqual(found["edge"]["predicted"]["lane"], 2)
        blocked = replays(frames, {3, 4, 5, 6}, selected)
        self.assertEqual(blocked["edge"]["reused"], 0)
        swept = replays(frames, set(range(2, 9)), selected)
        self.assertEqual(swept["edge"], dict(reused=7, predicted=Counter()))

    def test_replay_after_a_failed_lane_is_a_two_read_credit(self):
        before = work([
            "packed_access frames=1 payload_bytes=22 matched_rows=256 frame_rows=256 decoded_rows=256 "
            "mask_rows=0 lane_rows=0 gap_frames=0 shared_frames=0 references=1 donor_retries=1 "
            "donor_bytes=472 donor_rows=1024 donor_decoded_rows=512",
            "block_cache osp hits=0 misses=0 pread_calls=2 pread_bytes=472 evictions=0",
        ], "combined-words", True)
        after = work(["packed_certificate published=0 reused=1",
                      "block_cache osp hits=0 misses=0 pread_calls=0 pread_bytes=0 evictions=0"],
                     "combined-words-rank", True)
        check = rank_checks.compare(before, after)
        self.assertEqual(check["changed"], [])
        self.assertEqual((check["avoided_bytes"], check["osp_call_delta"]), (494, 2))
        for name in ("osp.calls", "osp.bytes", "read.requested_bytes", "materialized.triple_bytes"):
            bad = before.copy()
            bad[name] += 1
            with self.subTest(name=name), self.assertRaises(ValueError):
                rank_checks.compare(bad, after)
        before["candidate.rows"] = 1
        self.assertEqual(rank_checks.compare(before, after)["changed"], ["candidate.rows"])

    def test_reject_unaccounted_reuse_or_reservation(self):
        arm = "combined-words-edge-rank"
        pool = "packed_certificate_pool bytes=608 ranks=3908"
        rank_checks.budget(work([pool], arm, False), 1000206)
        for bad in ("packed_certificate published=0 reused=0",
                    "packed_certificate published=1 reused=0",
                    "packed_certificate_pool bytes=607 ranks=3908"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                work([bad], arm, False)
        for invalid in ("combined-words-edge", "adaptive-words-edge-rank"):
            with self.assertRaises(ValueError):
                work([pool], invalid, False)
        with self.assertRaises(ValueError):
            rank_checks.budget(work([pool, pool], arm, False), 1000206)

    def test_factorial_matched_controls(self):
        self.assertEqual(len(list(sessions(ranked(POLICIES)))), 22)
        arms = ranked(ARMS)
        self.assertEqual(len(arms), 22)
        self.assertEqual(len(list(contrasts(arms))), 22)
        for name, (store, flags) in arms.items():
            if name.endswith("-rank"):
                base = name.removesuffix("-rank")
                self.assertIn((base, name), set(contrasts(arms)))
                self.assertEqual((store, flags),
                                 ("AS", dict(arms[base][1], TL_PACKED_CERTIFICATE="ends")))
