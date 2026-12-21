"""Verify the original scatter and paired ordered target studies."""
from pathlib import Path
import unittest

import target_release


class TargetRelease(unittest.TestCase):
    def test_measured_pair(self):
        archive = Path(__file__).resolve().parents[2] / "results/vldb-target-order-v1"
        checked = target_release.verify(archive)
        self.assertEqual(checked["matched"], 6644)
        for name, row in checked["studies"].items():
            self.assertEqual(row["completed"], dict(diagnostic=6644, ids=6644, http=6644))
            self.assertEqual(row["placement"], name)
            self.assertEqual(row["workers"], 1056)
            self.assertEqual(row["rank_changes"], 0)
            self.assertEqual(row["removed"], 840)
        for store in ("control", "adaptive"):
            self.assertEqual(checked["calls"][store], dict(delta=0, same=1661))
        for store, fewer in (("combined", 254814), ("shared", 254790)):
            self.assertEqual(checked["calls"][store], dict(delta=-fewer, fewer=1000, same=661))
