"""The reference and worker allow different admissions, never different bags."""
import json
from pathlib import Path
import unittest

from check_join_limits import check, fixture


class MembershipReceipts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.graph, cls.overrides = fixture("membership", 1)
        cls.raw = (Path(__file__).parents[2] / "results/vldb-wave62/union61-1-1.json").read_bytes()

    def setUp(self):
        self.report = json.loads(self.raw)

    def verify(self):
        return check(self.report, self.graph, {}, overrides=self.overrides)

    def test_baseline_only_refusals(self):
        self.assertEqual(len(self.verify()), 8)
        self.report["baseline_overrides"].clear()
        with self.assertRaisesRegex(ValueError, "baseline refusals"):
            self.verify()

    def test_candidate_must_complete(self):
        a, b = self.report["blocks"][:2]
        b["samples"][0] = a["samples"][0]
        with self.assertRaisesRegex(ValueError, "wrong answer"):
            self.verify()

    def test_same_bytes_across_repeated_answers(self):
        self.report["blocks"][2]["samples"][-1]["wire_sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "wire digest"):
            self.verify()

    def test_recovery_cannot_restart(self):
        self.report["blocks"][0]["samples"][1]["start"] = 2
        with self.assertRaisesRegex(ValueError, "worker restart"):
            self.verify()


if __name__ == "__main__":
    unittest.main()
