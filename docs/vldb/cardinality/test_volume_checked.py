"""Retain every failed attempt even when a later independent count succeeds."""
from collections import Counter
from tempfile import TemporaryDirectory
from pathlib import Path
import unittest
import shutil

from . import volume_checked as checked, volume_comparison, volume_failure, volume_heap, volume_io
from audit_pack import parse

ROOT = volume_io.EVIDENCE


class VerifiedPaths(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.record, cls.checked, cls.groups = checked.verify(ROOT)

    def test_heap_change_preserves_arguments(self):
        expected = ["java", "-Xmx768m", "-XX:ActiveProcessorCount=1", "HdtVolume"]
        payload = b"original schedule"
        command, result = volume_heap.larger(lambda: (expected[:], payload))()
        self.assertEqual(command, [expected[0], "-Xmx1280m", *expected[2:]])
        self.assertIs(result, payload)
        for bad in (expected[2:], expected + ["-Xmx768m"]):
            with self.assertRaises(ValueError):
                volume_heap.larger(lambda: (bad[:], payload))()

    def test_incomplete_is_unusable(self):
        info = volume_failure.diagnostic(ROOT, checked.RECEIPT)
        self.assertEqual(info["incomplete"]["statuses"], {"count": 47, "timeout": 10})
        self.assertEqual(info["incomplete"]["accepted"], 0)
        self.assertEqual(info["incomplete"]["controls"], {"count": 22, "timeout": 2})
        with self.assertRaises(ValueError):
            volume_io.decode((ROOT / "failed.partial").read_bytes(), self.record["roster"], self.record["syntax"])
        with self.assertRaises(ValueError):
            volume_failure.diagnostic(ROOT, "1" * 64)

    def test_registered_gate(self):
        self.assertEqual(self.checked, parse((ROOT / "verified.json").read_bytes()))
        self.assertFalse(volume_comparison.errors(self.checked))
        self.assertEqual(self.checked["controls"], {"assigned": 24, "passed": 24, "failures": {}})
        self.assertEqual(self.checked["phases"]["primary"]["attempts"], 330)
        self.assertEqual(self.checked["phases"]["secondary"]["attempts"], 151)
        statuses = self.checked["phases"]["primary"]["statuses"]
        self.assertEqual(self.checked["phases"]["repeat"]["attempts"],
                         sum(statuses.get(reason, 0) for reason in volume_io.REVISIT))

    def test_selected_stages(self):
        assigned = set(self.record["roster"])
        for name, entries in self.groups.items():
            self.assertEqual(len(entries), self.checked["phases"][name]["statuses"].get("count", 0))
            self.assertTrue(entries.keys() <= assigned)
            assigned.difference_update(entries)
            self.assertTrue(all(method == f"hdt_path_{name}" for method, _ in entries.values()))
        seed = self.groups["primary"]
        for repeat in (False, True):
            for secondary in (False, True):
                pick = dict(seed)
                if repeat:
                    pick.update(self.groups["repeat"])
                if secondary:
                    pick.update(self.groups["secondary"])
                actual = checked.counts(include_repeat=repeat, include_secondary=secondary)
                self.assertEqual(actual, {k: v for k, (_, v) in pick.items()})
        with self.assertRaises(ValueError):
            checked.counts(include_repeat=1)

    def test_mutations(self):
        with TemporaryDirectory() as tmp:
            target = Path(tmp)
            for name in ("heap.json", "failed.partial", "failed.jsonl"):
                shutil.copyfile(ROOT / name, target / name)
            original = (ROOT / "capture.json").read_bytes()
            (target / "capture.json").write_bytes(original + b" ")
            with self.assertRaises(ValueError):
                checked.counts(target)
            (target / "capture.json").write_bytes(original)
            (target / "paths.out").write_bytes((ROOT / "paths.out").read_bytes()[:-1])
            with self.assertRaises(ValueError):
                checked.counts(target)
        bad = dict(status="count", phase="primary", key="example", rows=0)
        with self.assertRaises(ValueError):
            checked.partition([bad, bad | {"phase": "repeat"}])
        with self.assertRaises(ValueError):
            checked.partition([bad | {"rows": True}])
        incomplete = bad | {"status": "timeout", "rows": None}
        self.assertEqual(checked.partition([incomplete, bad | {"phase": "repeat"}]),
                         {"primary": {}, "repeat": {"example": ("hdt_path_repeat", 0)}, "secondary": {}})

    def test_profile_reconciles_every_activity(self):
        rows = volume_comparison.collect(ROOT, self.record)[1]
        panel = checked.profile(self.record, rows)
        for phase in checked.STAGES:
            status, activity = Counter(), Counter()
            for families in panel.values():
                for stages in families.values():
                    if phase not in stages:
                        continue
                    stage = stages[phase]
                    status.update(stage["statuses"])
                    self.assertEqual(sum(v for k, v in stage["accepted"].items() if k != "rows"),
                                     stage["statuses"]["count"])
                    if phase == "repeat":
                        self.assertEqual(sum(stage["transitions"].values()), sum(stage["statuses"].values()))
                    for k, n in stage["activity"].items():
                        activity[k] = max(activity[k], n) if k == "peak_live" else activity[k] + n
            summary = self.checked["phases"][phase]
            self.assertEqual(status, summary["statuses"])
            self.assertEqual(activity, summary["activity"])

    def test_cumulative_receipt(self):
        release = checked.release()
        self.assertEqual(release, parse((ROOT / "cumulative.json").read_bytes()))
        old = release["cumulative"]["historical"]
        for stage in ("calibrated", "diagnostic", *checked.STAGES):
            new = release["cumulative"][stage]
            for name, n in (("http", 116), ("ids", 690)):
                side = new[name]
                self.assertEqual(side["available"], n)
                self.assertEqual(side["verified"] + side["missing"]["queries"], n)
                self.assertGreaterEqual(side["verified"], old[name]["verified"])
            old = new
