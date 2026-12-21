"""Tripwires against accidentally accepting changed proof work or lost failures."""
import unittest

from frame_metrics import check_fixture, check_work, compare


def record():
    return dict(v=1, strategy="meeting", eligible=True, reason="eligible", rows=21,
                sources=2, targets=3, pairs=5, plus=True, inverse=False, predicate_known=True,
                events=14, edges=9, rounds=7, counts=0, fallback=False, pruned_edges=0,
                gap_hits=0, walk_hits=0, trace_omitted=False, seeks=14, scheduler_ns=1000,
                probe_ns=400, peak_bytes=321, frame_resumes=0, frame_advances=0, frame_ends=0,
                direct_rounds=0, root_questions=0, root_bounds=0, root_members=0,
                demand_sha256="a" * 64)


def fast():
    return dict(record(), seeks=8, peak_bytes=4900, frame_resumes=8, frame_advances=6, frame_ends=1,
                direct_rounds=7, root_questions=4, root_bounds=1, root_members=2, lane_reads=2,
                lane_seeks=3, lane_advances=3, lane_members=1)


class FrameAudit(unittest.TestCase):
    def test_exact_order_and_work(self):
        check_work(record(), "control", ordered=True)
        check_work(fast(), "carry", ordered=True)
        compare(record(), fast(), "carry")
        for field, value in (("demand_sha256", "b" * 64), ("pairs", 4), ("events", 13), ("seeks", 7),
                             ("peak_bytes", 9999), ("counts", 1), ("walk_hits", 3)):
            with self.assertRaises(ValueError, msg=field):
                compare(record(), dict(fast(), **{field: value}), "carry")
        for field, value in (("frame_resumes", 5), ("root_bounds", 3), ("frame_ends", 6), ("events", 15),
                             ("lane_reads", 9), ("lane_advances", True), ("lane_members", 3),
                             ("direct_rounds", 6), ("demand_sha256", "x" * 64)):
            with self.assertRaises(ValueError, msg=field):
                check_work(dict(fast(), **{field: value}), "packed", ordered=True)

    def test_projections_account_for_donor_attempts_and_mixed_storage(self):
        both = dict(fast(), project_probes=2, project_plain=0, project_gap=0, project_shared=1,
                    project_fallback=1, peak_bytes=24576)
        check_work(both, "project", ordered=True)
        mixed = dict(both, project_probes=1, project_fallback=0)
        check_work(mixed, "project-carry", ordered=True)
        compare(record(), mixed, "project-carry")
        for key, value in (("project_probes", 0), ("project_probes", 3), ("project_plain", 1),
                           ("project_gap", True), ("project_fallback", 0)):
            with self.assertRaises(ValueError, msg=key):
                check_work(dict(both, **{key: value}), "project", ordered=True)
        with self.assertRaises(ValueError):
            check_work(both, "carry", ordered=True)
        with self.assertRaises(ValueError):
            compare(record(), dict(mixed, peak_bytes=65536), "project")

    def test_rejections_are_never_speedups(self):
        old = dict(status="ok", id="x", batches=[record()])
        rows = {"main": [dict(old, status="memory_limit", batches=[])], "frame-control": [old],
                "frame-packed": [dict(old, batches=[dict(fast(), fallback=True)])],
                "frame-carry": [dict(old, batches=[fast()])]}
        self.assertEqual(check_fixture(dict(diagnostics=True), rows),
                         dict(memory_limit=1, ordered=2, fallback=1))
        rows["frame-control"][0] = dict(old, status="timeout", batches=[])
        self.assertEqual(check_fixture(dict(diagnostics=True), rows),
                         dict(memory_limit=1, timeout=1, unpaired=1, fallback=1))
        with self.assertRaises(ValueError):
            check_fixture(dict(diagnostics=False), rows)


class MirroredTails(unittest.TestCase):
    @staticmethod
    def launches():
        return [dict(block=i // 2, worker=10+i, repeat=j, status="ok", id="p",
                     http_ns=(25*i+j+1) * 10**6)
                for i in range(4) for j in range(-1, 25)]

    def test_matching_removals_rotation_and_ties(self):
        from frame_effects import tail
        rows = self.launches()
        metrics = tail(rows, "http")
        self.assertEqual(metrics["workers"], [10, 11, 12, 13])
        self.assertEqual(metrics["p99_without_launch_ms"], [100, 100, 100, 75])
        self.assertEqual(metrics["p99_by_rotation_ms"], [50, 100])
        self.assertEqual([s["ns"] for s in metrics["at_or_above_p99"]], [100000000, 99000000])
        rows[1]["http_ns"] = rows[-2]["http_ns"]
        self.assertEqual(len(tail(rows, "http")["at_or_above_p99"]), 3)
        rows[-1]["status"] = "memory_limit"
        del rows[-1]["http_ns"]
        metrics = tail(rows, "http")
        self.assertEqual(metrics["p99_by_rotation_ms"], [99, 99])
        self.assertEqual(len(metrics["at_or_above_p99"]), 2)
        with self.assertRaises(ValueError):
            tail(rows[:-26], "http")
