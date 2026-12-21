import unittest

from .sign_capture import DIRECTORY, audit
from .sign_report import verify


class PrefixProjection(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.header, *cls.rows = audit.lines(DIRECTORY / "runs.jsonl")

    def test_diagnostic_requires_the_exact_mirrored_schedule(self):
        summary = verify(self.header, self.rows)
        self.assertEqual((summary["attempts"], summary["verified"]), (495, 495))
        self.assertEqual((summary["audit_attempts"], summary["diagnostics_per_cell"]), (45, 10))
        self.assertEqual(summary["structure"]["tight"]["twice"]["delta"], 1363)
        self.assertEqual(summary["structure"]["tight"]["guard"]["delta"], 0)
        self.assertEqual(summary["structure"]["alternating"]["exact"]["inspected"], 4096)
        with self.assertRaises(ValueError):
            verify(self.header, self.rows[:-1])

    def test_changed_clock_sign_and_digest_fail(self):
        order = next(i for i, row in enumerate(self.rows) if row["block"] == 0 and row["arm"] == "guard")
        original = self.rows[order]
        for delta in (dict(sign_prefix_ns=original["replay_ns"]+1), dict(sign_prefix_labels=0),
                      dict(demand_sha256="0"*64), dict(complement=not original["complement"])):
            records = self.rows.copy()
            records[order] = original | delta
            with self.assertRaises(ValueError):
                verify(self.header, records)

    def test_omitting_a_timeout_from_the_medians_would_be_misleading(self):
        records = self.rows.copy()
        records[-1] = {k: records[-1][k] for k in
                       ("id", "arm", "block", "status", "start", "peak_reserved_bytes")}
        records[-1]["status"] = "timeout"
        summary = verify(self.header, records)
        self.assertEqual(summary["failures"], records[-1:])
        self.assertEqual(summary["verified"], 494)
        self.assertNotIn("diagnostic_medians", summary)
