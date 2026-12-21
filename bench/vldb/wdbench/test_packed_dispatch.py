"""Invented cases for the compressed join applicability diagnostic."""
import io
import json
from types import SimpleNamespace
import unittest

from packed_dispatch import events, sample, shape
from prepare import Case


def case(pattern, category="multiple_bgps"):
    return Case(category, 1, b"SELECT * WHERE { " + pattern + b" }")


class Dispatch(unittest.TestCase):
    def test_unary_restrictions_must_share_a_variable_and_fix_the_predicate(self):
        self.assertEqual(shape(case(b'?x1 <p> "a . b"@en . <c> <q> ?x1')), "single")
        self.assertEqual(shape(case(b'?x1 <p> <c> . ?x1 a <t> . ?x1 <q> ?x2')), "multi")
        for pattern in (b'?x1 <p> <c> . ?x2 <q> <c>',
                        b'<a> ?x1 <c> . ?x1 <q> <c>',
                        b'?x1 <p> ?x1 . ?x1 <q> <c>'):
            self.assertEqual(shape(case(pattern)), "no_pair")
        self.assertEqual(shape(case(b'?x1 <p> .')), "unparsed")
        self.assertEqual(shape(case(b'anything', "paths")), "other")

    def test_projection_rows_are_disjoint_and_donor_retries_are_charged(self):
        row = (b"packed_access frames=5 payload_bytes=439 matched_rows=848 frame_rows=893 "
               b"decoded_rows=254 mask_rows=256 lane_rows=383 gap_frames=1 shared_frames=1 "
               b"references=3 donor_retries=1 donor_bytes=1548 donor_rows=1280 donor_decoded_rows=640")
        counts = events(row + b"\n" + row)
        self.assertEqual(counts["access.mask_rows"], 512)
        self.assertEqual(counts["access.donor_bytes"], 3096)
        self.assertEqual(events(row + b" ignored"), {})
        for bad in [row.replace(b"mask_rows=256", b"mask_rows=255"),
                    row.replace(b"references=3", b"references=1"),
                    row.replace(b"donor_rows=1280", b"donor_rows=5000"),
                    row.replace(b"donor_bytes=1548", b"donor_bytes=83")]:
            with self.assertRaises(ValueError):
                events(bad)

    def test_workspace_requests_keep_admissions_separate_from_declines(self):
        good = b"packed_workspace state=admitted retained=714 scratch=14834"
        lost = b"packed_workspace state=declined retained=2048 scratch=296960"
        counts = events(b"\n".join([good, good, lost, good + b" extra"]))
        self.assertEqual(counts, {"workspace.admitted": 2, "workspace.admitted.retained": 1428,
                                  "workspace.admitted.scratch": 29668, "workspace.declined": 1,
                                  "workspace.declined.retained": 2048, "workspace.declined.scratch": 296960})
        for bad in (good.replace(b"714", b"0"), good.replace(b"14834", b"12288"),
                    lost.replace(b"296960", b"296961")):
            with self.assertRaises(ValueError):
                events(bad)

    def test_completed_folds_are_distinct_from_built_postings(self):
        log = b"packed_intersection inputs=3 rows=161"
        empty = b"packed_intersection inputs=8 rows=0"
        out = events(b"\n".join([log, empty, log + b" garbage"]))
        self.assertEqual(out, {"intersection.inputs3": 1, "intersection.inputs8": 1, "intersection.rows": 161})
        for bad in (log.replace(b"=3", b"=1"), log.replace(b"=3", b"=9"),
                    log.replace(b"161", str(1 << 64).encode())):
            with self.assertRaises(ValueError):
                events(bad)

    def test_gap_mask_anchors_and_widths(self):
        row = b"packed_gap_mask rows=765 anchors=8 width1=1 width2=0 width3=2 width4=0"
        self.assertEqual(events(row), {"gap_mask.rows": 765, "gap_mask.anchors": 8,
                                      "gap_mask.width1": 1, "gap_mask.width3": 2})
        for bad in [row.replace(b"anchors=8", b"anchors=763"), row.replace(b"width1=1", b"width1=0")]:
            with self.assertRaises(ValueError):
                events(bad)

    def test_singleton_and_unversioned_posting_counters(self):
        raw = (b"packed_unary rows=500 direct_frames=1\n"
               b"packed_tail action=hit shape=sparse rows=777 bytes=500 direct_frames=0\n")
        self.assertEqual(events(raw), {"frames.direct": 1, "unary.calls": 1, "unary.rows": 500,
                                       "tail.hit": 1, "tail.sparse": 1})

    def test_only_recognized_counters_survive(self):
        raw = (b'packed_seed access=attempt rows=0\n'
               b'packed_tail action=build shape=sparse rows=700 bytes=256 direct_frames=2 osp_frames=1 gap_frames=0\n'
               b'packed_seed access=packed-seed rows=10\n'
               b'packed_seed access=private rows=0\n'
               b'packed_seed access=plain-seed rows=10 secret\n'
               b'packed_tail action=hit shape=dense rows=1\n')
        self.assertEqual(events(raw), {"seed.attempt": 1, "seed.packed-seed": 1,
                                      "tail.build": 1, "tail.sparse": 1,
                                      "frames.direct": 2, "frames.osp": 1})

    def test_empty_proof_and_order_change_do_not_count_as_a_packed_hit(self):
        raw = (b"packed_seed access=diagonal-empty rows=0\n"
               b"packed_seed access=chain rows=55\n"
               b"packed_seed access=pair rows=800\n")
        self.assertEqual(events(raw), {"seed.diagonal-empty": 1, "seed.chain": 1, "seed.pair": 1})

    def test_scratch_admission_is_not_a_completed_projection(self):
        raw = (b"packed_scratch source=declined requested=1048576\n"
               b"packed_scratch source=borrowed requested=1048576\n"
               b"packed_scratch source=local requested=1\n")
        self.assertEqual(events(raw), {"scratch.declined": 1, "scratch.borrowed": 1})

    def test_multiway_reorders_are_not_fused_seeds(self):
        raw = (b"packed_multi policy=feedback input_rows=2000 rounds=3 changes=1 resident=0 "
               b"target_blocks=200 visits=120 direct_frames=83\n")
        self.assertEqual(events(raw), {"multi.feedback": 1, "multi.rounds": 3, "multi.changes": 1,
                                      "frames.target": 200, "frames.visits": 120, "frames.direct": 83})

    def test_fence_visits_are_separate_from_postings(self):
        raw = (b"packed_filter mode=fence input_rows=65 target_blocks=300 visits=51 direct_frames=49\n"
               b"packed_filter mode=sweep input_rows=65 target_blocks=300 visits=321 direct_frames=30\n")
        self.assertEqual(events(raw), {"filter.fence": 1, "filter.sweep": 1, "frames.target": 600,
                                      "frames.visits": 372, "frames.direct": 79})

    def test_directory_method_and_comparisons(self):
        raw = (b"packed_directory method=gallop words=35 comparisons=52\n"
               b"packed_directory method=private words=3 comparisons=4\n"
               b"packed_directory method=gallop words=1 comparisons=17 partial\n")
        self.assertEqual(events(raw), {"directory.gallop": 1, "directory.words": 35,
                                      "directory.comparisons": 52})

    def test_read_grouping_charges_every_intervening_byte(self):
        row = b"packed_fetch multiple=2 requested=3 payload=300 contiguous=3 calls=2 fetched=449 price=150"
        self.assertEqual(events(row), {"fetch.twice": 1, "fetch.requested": 3, "fetch.payload": 300,
                                      "fetch.contiguous": 3, "fetch.calls": 2, "fetch.fetched": 449,
                                      "fetch.allowance": 150})
        self.assertEqual(events(row + b" partial"), {})
        for bad in [row.replace(b"449", b"451"), row.replace(b"150", b"151"), row.replace(b"calls=2", b"calls=4")]:
            with self.assertRaises(ValueError):
                events(bad)

    def test_progressive_coverage_is_separate_from_read_and_carry(self):
        parsed = events(b"packed_progressive targets=2 reused=31\n"
                        b"packed_multi policy=progressive input_rows=220 rounds=2 changes=0 "
                        b"resident=0 target_blocks=80 visits=11 direct_frames=12")
        self.assertEqual(parsed["coverage.targets"], 2)
        self.assertEqual(parsed["coverage.reused"], 31)
        self.assertEqual(parsed["frames.visits"], 11)
        self.assertEqual(parsed["multi.progressive"], 1)
        self.assertNotIn("frames.replays", parsed)
        for bad in (b"packed_progressive targets=0 reused=8", b"packed_progressive targets=8 reused=0"):
            with self.assertRaises(ValueError):
                events(bad)

    def test_boundary_replays_are_separate_from_checked_reads(self):
        raw = (b"packed_carry replays=6\n"
               b"packed_carry replays=8 partial\n"
               b"packed_filter mode=carry input_rows=2918 target_blocks=300 visits=88 direct_frames=40\n"
               b"packed_multi policy=carry input_rows=2287 rounds=4 changes=1 resident=0 target_blocks=512 visits=20 direct_frames=18\n")
        self.assertEqual(events(raw), {"filter.carry": 1, "multi.carry": 1, "multi.rounds": 4, "multi.changes": 1,
                                      "frames.target": 812, "frames.visits": 108, "frames.replays": 6, "frames.direct": 58})

    def test_timeout_never_recycles_previous_evidence_or_reveals_query(self):
        log = io.BytesIO(b'packed_seed access=packed-seed rows=10\n')
        worker = SimpleNamespace(ask=lambda q: (dict(status="timeout", wall_ns=3, debug=q), None))
        row = sample(worker, case(b'?x1 a <secret>'), log, None)
        self.assertEqual(row["status"], "timeout")
        self.assertFalse(row["events"])
        self.assertNotIn("secret", json.dumps(row))
        self.assertNotIn("wall_ns", row)
