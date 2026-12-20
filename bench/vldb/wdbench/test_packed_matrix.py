import unittest

from packed_matrix import compare, summary


class Replay(unittest.TestCase):
    def test_changed_failures_and_missing_answers_are_not_equal(self):
        ok = [1, "1" * 64]
        before = dict(a=ok, b="memory_limit", c="timeout", d=ok, e=ok, f="timeout")
        after = dict(a=ok, b="oversized_rows", c=ok, d="timeout", e=[1, "2" * 64], f="timeout")
        self.assertEqual(compare(before, after),
                         dict(equal=1, unchanged_failure=1, changed_failure={"b": ["memory_limit", "oversized_rows"]},
                              lost={"d": "timeout"}, gained={"c": "timeout"}, mismatch=["e"]))
        with self.assertRaises(ValueError):
            compare(before, {"a": ok})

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
