"""Independent controls, bounded reads and resistance to substituted measurements."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from . import acquire, calibration, checked, comparison, direct_ledger, inequalities, java, screen
from .capture import OUT, load
from .capture import canonical
from audit_pack import parse
from prepare import digest


class DirectChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = java.EVIDENCE
        cls.controls, _, _ = checked.reconcile(cls.root)

    def test_controls_before_use(self):
        self.assertEqual(parse((self.root / "checked.json").read_bytes()), self.controls)
        self.assertTrue(self.controls["original_strict_failure"])
        self.assertTrue(checked.blocked(self.controls))
        third, _, _ = calibration.verify(self.root)
        self.assertEqual(third, parse((self.root / "calibration.json").read_bytes()))
        self.assertFalse(calibration.blocked(third))
        for pairs in ([{"rows": None, "status": "timeout"}],
                      [{"rows": 1, "status": "count"}, {"rows": 2, "status": "count"}]):
            altered = deepcopy(third)
            altered["evidence"] = calibration.validate_attempts(dict(enumerate(pairs)), 1)
            self.assertTrue(calibration.blocked(altered))
        self.assertTrue(calibration.blocked(dict(third, earlier_disagreements=True)))
        self.assertEqual(self.controls["controls_with_supplement"]["scan"]["statuses"], {"match": 6})
        self.assertEqual(self.controls["controls_with_supplement"]["join"]["statuses"], {"match": 12, "timeout": 1})

    def test_reject_manifest_splicing(self):
        with TemporaryDirectory() as tmp:
            packet = Path(tmp)
            for name in ("scan.out", "join.out", "capture.json"):
                (packet / name).write_bytes((self.root / name).read_bytes())
            record = acquire.registration()
            data = (packet / "scan.out").read_bytes()
            (packet / "scan.out").write_bytes(data[:-1])
            with self.assertRaisesRegex(ValueError, "capture receipt"):
                comparison.collect(packet, record)
            receipt = parse((packet / "capture.json").read_bytes())
            receipt["stages"]["scan"] = digest(data[:-1])
            (packet / "capture.json").write_bytes(canonical(receipt))
            with self.assertRaisesRegex(ValueError, "incomplete"):
                comparison.collect(packet, record)

    def test_ledger(self):
        data = comparison.compare(self.root)
        self.assertEqual(parse((self.root / "verified.json").read_bytes()), parse(canonical(data)))
        self.assertFalse(comparison.errors(data))
        full = direct_ledger.assess(self.root, load(OUT / "observations.json.gz"), include_diagnostic=True)
        self.assertEqual(parse((self.root / "augmented.json").read_bytes()), parse(canonical(full)))
        self.assertEqual(full["all_direct"]["disagreements"], {})
        sizes = calibration.counts(self.root)
        augmented = calibration.counts(self.root, include_diagnostic=True)
        self.assertTrue(sizes.items() <= augmented.items())
        self.assertEqual(digest(canonical(augmented)), self.controls["augmented_sizes_sha256"])
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            calibration.counts(self.root, include_diagnostic=1)
        self.assertEqual(digest(canonical(sizes)), self.controls["primary_sizes_sha256"])
        self.assertEqual({key: pair[1] for key, pair in data["wide_sizes"].items()},
                         {key: n for key, n in sizes.items() if n >= 2**64})
        self.assertEqual(len(sizes), self.controls["primary_exact"])
        self.assertGreater(max(sizes.values()), 2**64)
        self.assertEqual(data["focus"]["single_bgps"]["cases"]["incomplete_count"], 74)

    def test_empty_and_missing_are_distinct(self):
        keys = ["empty", "unsupported", "different"]
        observed = dict(empty=dict(rows=0), unsupported=dict(rows=None, status="path"), different=dict(rows=0))
        prior = {k: ("reference", [n, "hash"]) for k, n in zip(keys, [0, 0, 1], strict=True)}
        control = screen.controls(observed, keys, prior)
        self.assertEqual(control["statuses"], dict(match=1, path=1, different=1))
        self.assertEqual(control["differences"], [("different", 0, 1)])

    def test_lower_claims(self):
        trace = inequalities.assess({"zero": 0, "skip": 7, "fail": 4, "wide": 2**80},
                                    {"zero": 0, "fail": 0, "wide": 2**90})
        self.assertEqual(trace["disagreements"], 1)
        self.assertEqual(trace["totals"]["new_exact"], 3)
        self.assertEqual(trace["totals"]["unknown_to_empty"], 1)
        self.assertEqual(trace["totals"]["above_checked"], 1)
        with self.assertRaisesRegex(ValueError, "invalid"):
            inequalities.assess({"k": True}, {})
        with self.assertRaisesRegex(ValueError, "invalid"):
            inequalities.assess({"k": 0}, {"k": -1})
