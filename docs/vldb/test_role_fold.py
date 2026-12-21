"""Adversarial checks of the suffix cut, payment ownership and clock independence."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from . import role_fold as fold


class Fold(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.work = TemporaryDirectory()
        cls.addClassCleanup(cls.work.cleanup)
        cls.binary = Path(cls.work.name) / "model"
        fold.compile_profiler(cls.binary)

    def forecasts(self, graph, left, right):
        path = self.binary.with_suffix(".bin")
        fold.guard.write(sorted(graph), path)
        q = dict(left=left, right=right, predicate=10)
        return dict(fold.variants(fold.guard.execute(self.binary, path, "role", q)))

    def test_promoted_source(self):
        # Two source aliases, one colliding target, six other classes.
        targets = [1, *range(3, 9)]
        graph = [(1, 10, 1), (2, 10, 1)] + [(i+10, 11, i) for i in targets[1:]]
        rows = self.forecasts(graph, [(1, 3), (2, 2), (2, 5)], [(y, 2) for y in targets])
        views = rows["Marks", "Forward", 1]
        control, _, _ = views["selected"]
        counts, charges, skipped = views["combined"]
        self.assertEqual((control["mass"], control["diagonal"]), (20, 6))
        self.assertEqual((control["cells"], control["pairs"]), (7, 13))
        self.assertEqual((counts["cells"], counts["pairs"]), (1, 1))
        self.assertEqual((charges["checks"], charges["rows"], charges["slots"]), (2, 2, 12))
        self.assertEqual((charges["credited"], skipped["amount"]), (1, 14))
        self.assertEqual(rows["Marks", "Reverse", 1]["combined"][1]["checks"], 0)

    def test_identity_and_strict_capacity_cut(self):
        targets = [2, 3, 4, 5, 6]
        graph = [(6, 10, 1)] + [(i+10, 11, i) for i in targets]
        rows = self.forecasts(graph, [(6, 1)], [(y, 1) for y in targets])
        views = rows["Raw", "Forward", 1]
        self.assertEqual(views["fold"][1]["rows"], 0)  # Four left, C(1)+1.
        counts, charges, skipped = views["combined"]
        self.assertEqual((counts["pairs"], counts["mass"]), (1, 1))
        self.assertEqual((charges["slots"], skipped["identities"]), (4, 1))
        self.assertEqual((charges["tested"], charges["rejected"]), (1, 1))

    def test_rejected_hit_advances_clock(self):
        # Target 3 shares the incoming class of 1. The cursor drops 3,
        # then passes it on the non-demanded owner 4.
        graph = [(5, 10, i) for i in (1, 3, 4)] + [(9, 10, 4)]
        rows = self.forecasts(graph, [(5, 1)], [(3, 1)])
        counts, charges, _ = rows["Marks", "Forward", 0]["combined"]
        self.assertEqual((counts["forward"], counts["ends"], counts["mass"]), (2, 0, 1))
        self.assertEqual((charges["tested"], charges["rejected"]), (2, 1))
