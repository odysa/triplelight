"""Independent small examples around the mask eligibility and suffix thresholds."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from . import role_popcount as model


class Popcount(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.work = TemporaryDirectory()
        cls.addClassCleanup(cls.work.cleanup)
        cls.binary = Path(cls.work.name) / "popcount"
        model.compile_profiler(cls.binary)

    def query(self, graph, left, right):
        path = self.binary.with_suffix(".bin")
        model.guard.write(sorted(graph), path)
        packet = dict(predicate=10, left=[(k, 2) for k in left], right=[(j, 3) for j in right])
        return model.decode(model.guard.execute(self.binary, path, "role", packet))

    def test_threshold_and_blank_owner(self):
        # 2 is active, but is an object of no edge. Its empty owner still counts.
        for n, slots, capacity in ((3, 0, 0), (4, 3, 1), (128, 127, 1), (129, 128, 3)):
            right = list(range(2, n+2))
            graph = [(1, 10, 3), (2, 11, 3)] + [(y+1000, 11, y) for y in right[1:]]
            r = self.query(graph, [1], right)
            p = r["Marks", "Forward", 0]
            self.assertEqual((p["targets"], p["slots"], p["capacity"]), (n, slots, capacity))
            self.assertEqual((p["mass"], p["hits"]), (6, int(slots > 0)))
            self.assertEqual(r["Marks", "Reverse", 0]["slots"], 0)

    def test_skipped_star_and_strict_improvement(self):
        graph = [(1, 10, 3), (2, 11, 3), (4, 11, 4)]
        short = self.query(graph, [1], [2, 3, 1])["Raw", "Forward", 1]
        self.assertEqual((short["pairs"], short["rows"]), (2, 0))
        long = self.query(graph, [1], [2, 3, 1, 4])["Raw", "Forward", 1]
        self.assertEqual((long["slots"], long["identities"], long["credited"]), (3, 1, 1))
        self.assertEqual((long["diagonal"], long["amount"], long["mass"]), (6, 6, 12))

    def test_promoted_source_before_first_target(self):
        graph = [(1, 10, 1), (2, 10, 1), (13, 11, 3), (14, 11, 4)]
        p = self.query(graph, [1, 2], [1, 3, 4])["Marks", "Forward", 1]
        self.assertEqual((p["sources"], p["left"]), (1, 2))
        self.assertEqual((p["rows"], p["slots"], p["skipped_cells"]), (1, 3, 1))
        self.assertEqual((p["diagonal"], p["amount"], p["mass"]), (6, 6, 12))

    def test_promoted_target_does_not_consume_an_owner(self):
        for n, capacity in ((129, 1), (130, 3)):
            targets = list(range(1, n+1))
            graph = [(1, 10, 1), (1, 10, 2)] + [(y+1000, 11, y) for y in targets[2:]]
            p = self.query(graph, [1], targets)["Marks", "Forward", 1]
            self.assertEqual((p["targets"], p["right"], p["capacity"]), (n-1, n, capacity))
            self.assertEqual((p["diagonal"], p["mass"]), (6, 12))
