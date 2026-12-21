import unittest
from pathlib import Path

from audit_pack import encoded
from packed_matrix import compare, proof_value, replay, summary


class Replay(unittest.TestCase):
    def test_public_matrix_replays_all_arms(self):
        root = Path(__file__).resolve().parents[2] / "results/vldb-packed-v5"
        report = replay(root, root / "reference.json")
        self.assertEqual(encoded(report), (root / "matrix.json").read_bytes())
        self.assertEqual(report["lost_or_mismatched"], [])
        checks = report["physical"]["checks"]
        self.assertEqual(len(checks), 38)
        self.assertEqual(sum(c["matched"] for c in checks.values()), 2764)

    def test_changed_failures_and_missing_answers_are_not_equal(self):
        ok = [1, "1" * 64]
        before = dict(a=ok, b="memory_limit", c="timeout", d=ok, e=ok, f="timeout")
        after = dict(a=ok, b="oversized_rows", c=ok, d="timeout", e=[1, "2" * 64], f="timeout")
        self.assertEqual(compare(before, after),
                         dict(equal=1, unchanged_failure=1, changed_failure={"b": ["memory_limit", "oversized_rows"]},
                              lost={"d": "timeout"}, gained={"c": "timeout"}, mismatch=["e"]))
        with self.assertRaises(ValueError):
            compare(before, {"a": ok})

    def test_product_bounds_and_late_zero(self):
        self.assertIsNone(proof_value(dict(at_least=100002, factors=[{"rows": 2}, {"at_least": 50001}])))
        empty = [0, "1" * 64]
        self.assertEqual(proof_value(dict(rows=0, typed=empty, factors=[{"at_least": 100001}, {"rows": 0}])), empty)
        for bad in (dict(at_least=100000), dict(at_least=100001, typed=empty),
                    dict(rows=1, typed=empty), dict(at_least=120000, factors=[{"at_least": 120000}]),
                    dict(at_least=100003, factors=[{"rows": 2}, {"at_least": 50001}])):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                proof_value(bad)

    def test_policy_exposure_and_success_are_distinct(self):
        rows = [dict(status="memory_limit", events={"multi.adaptive": 1, "scratch.borrowed": 1}),
                dict(status="ok", events={"multi.adaptive": 2, "multi.rounds": 9})]
        report = summary(rows, "full", "adaptive", True)
        self.assertEqual(report["counters"]["multi.adaptive"], 3)
        self.assertEqual(report["queries"]["multi.adaptive"], 2)
        self.assertEqual(report["completed"]["multi.adaptive"], 1)
        self.assertNotIn("scratch.borrowed", report["completed"])
        for settings in [("off", "adaptive", True), ("plain", "adaptive", True),
                         ("stream", "off", True), ("full", "adaptive", False)]:
            with self.subTest(settings=settings), self.assertRaises(ValueError):
                summary(rows, *settings)
