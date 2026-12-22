"""Check signatures, full execution and retained negative controls for clipped coverage."""
from collections import Counter
from hashlib import sha256
from pathlib import Path
import unittest

import clip_release as audit
from clip_return import explain


ROOT = Path(__file__).resolve().parents[2] / "results/vldb-packed-clipped"


class Receipt(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = audit.replay(ROOT)
        cls.physical = cls.report["physical"]

    def test_measured_source(self):
        for name, seal in (
            ("physical", "d660c178c9deb72058d3ac40c98f223909a044e186c486fbc4940e3b1c4cf30b"),
            ("processing", "f5df3c4a27e511f02ff329d6ae6d7c6bc4eb50a29f04190d57779f54b5ecdadd"),
        ):
            source = ROOT / f"{name}.json.gz"
            self.assertEqual(sha256(source.read_bytes()).hexdigest(), seal)
            self.assertEqual(audit.read(source)["setup"]["worker"], dict(
                revision="ec523bc2e6b10ee84bd203e3b141fd171cef9182",
                sha256="ebdb47ab13ad01c711ebd1b041895949b7259ce3bd40cb797d22f0831ec2186e"))
        self.assertEqual(audit.digest(self.report),
                         "c67dcdb472fc37f5ed15aadfeec9469785f3ed4f9a05f194348d371e209040fc")

    def test_every_call(self):
        measured = self.report["processing"]
        self.assertEqual(self.report["failures"], [])
        self.assertEqual(self.physical["samples"], 3072)
        self.assertEqual(self.physical["prior_checks"], 192)
        self.assertEqual(self.physical["prior_differences"], [])
        self.assertEqual(measured["samples"], 30720)
        self.assertEqual(measured["paired"], 30720)
        self.assertEqual(measured["route_errors"], [])
        self.assertEqual({group["n"] for group in measured["call_ns"].values()}, {192})
        self.assertEqual({group["n"] for group in measured["child_cpu_us"].values()}, {8})

    def test_disclosed_forecast_failures(self):
        errors = self.physical["prediction_errors"]
        self.assertEqual(len(errors), 6)
        self.assertTrue(all((key[0], key[1], key[3]) == (64, "cross", 8)
                            and set(diff) == {"hits"} for key, diff in errors))
        self.assertEqual(explain(ROOT), dict(post_hoc=True, calls=3072, errors=[]))

    def test_transfer_and_interference(self):
        def totals(budget, panel, arm):
            return sum((r for k, r in self.physical["totals"].items()
                        if k.startswith(f"{budget}-{panel}-{arm}-")), Counter())
        for budget, panel, scalar, combined, larger in (
            (64, "same", 787169, 783774, 15), (64, "cross", 875992, 868990, 18),
            (11, "same", 2443427, 2447047, 14), (11, "cross", 1427294, 1410071, 17),
        ):
            self.assertEqual(totals(budget, panel, "cursor")["bytes"], scalar)
            self.assertEqual(totals(budget, panel, "combined")["bytes"], combined)
            diffs = Counter()
            for cache, group, i, _, arm, changes in self.physical["paired_changes"]:
                if (cache, group, arm) == (budget, panel, "cursor"):
                    diffs[i] += changes.get("bytes", 0)
            self.assertEqual(sum(d > 0 for d in diffs.values()), larger)
        self.assertEqual(totals(64, "cross", "combined")["reused"], 2606)
        self.assertEqual(totals(64, "cross", "combined")["changes"], 0)
        self.assertEqual(totals(64, "cross", "carry")["reused"], 16)
