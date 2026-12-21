"""The first-pass failure and its four independently scheduled diagnostics stay separate."""
from copy import deepcopy
import unittest

from . import followup, java, screen
from audit_pack import parse


class BeforeDiagnostic(unittest.TestCase):
    def test_original_strict_failure(self):
        data = screen.inspect(java.EVIDENCE)
        self.assertEqual(data, parse((java.EVIDENCE / "controls.json").read_bytes()))
        self.assertEqual(data["controls"]["scan"]["syntactically_supported"]["statuses"], {"match": 6})
        supported = data["controls"]["join"]["syntactically_supported"]["statuses"]
        self.assertEqual(supported, {"match": 12, "timeout": 1})
        self.assertTrue(screen.conflicts(data))
        self.assertFalse(data["disputes"] or data["method_differences"])
        with self.assertRaisesRegex(ValueError, "unresolved"):
            screen.counts(java.EVIDENCE)
        self.assertEqual(data["all_sizes_sha256"], followup.EXPECTED)

    def test_extended_budgets(self):
        settings = followup.plan(java.EVIDENCE)
        self.assertEqual(settings["join"], ["multiple_bgps/17", "opts/361", "multiple_bgps/604", "opts/349"])
        self.assertEqual(settings["control"], "multiple_bgps/17")
        self.assertEqual(settings["limits"], dict(join_seconds=120, join_searches=120_000_000, join_visits=900_000_000))
        edited = deepcopy(settings)
        edited["join"] = ["probe"]
        self.assertEqual(followup.validate(b"J 0 count 1 120000000 900000000 0 0 1\nE 1\n", edited)["probe"]["rows"], 1)
        for raw in (b"J 0 count 1 120000001 1 0 0 1\nE 1\n", b"J 0 count 1 1 900000001 0 0 1\nE 1\n",
                    b"J 0 algebra - 0 0 0 0 0\nE 1\n", b"J 0 timeout 1 1 1 0 0 0\nE 1\n"):
            with self.assertRaises(ValueError):
                followup.validate(raw, edited)
