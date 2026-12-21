"""Sharp ordered gaps, suspended list ends and already registered owner ranks."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from . import role_threshold as model


class Threshold(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.work = TemporaryDirectory()
        cls.addClassCleanup(cls.work.cleanup)
        cls.binary = Path(cls.work.name) / "threshold"
        model.compile_profiler(cls.binary)

    def forward(self, n, edges):
        path = self.binary.with_suffix(".bin")
        targets = [100*(i+1) for i in range(n)]
        graph = [(s, 11, t) for s, t in edges] + [(z+50000, 12, z) for z in targets]
        model.guard.write(sorted(graph), path)
        packet = dict(predicate=11, left=[(1, 1)], right=[(z, 1) for z in targets])
        rows = model.decode(model.guard.execute(self.binary, path, "role", packet))
        return rows["Raw", "Forward", 0]

    def test_sharp_interior_bound(self):
        for n in (1, 2, 3, 5, 16, 31, 64, 65, 96, 127, 128):
            # Repeatedly consume the next lowest interior gap.
            edges = [(1, i*100+50) for i in range(1, n-1)] or [(1, 150)]
            row = self.forward(n, edges)
            self.assertEqual(row["finger_interior"], max(0, n-2))
            self.assertEqual(row["gallops"], row["finger_interior"])
            self.assertEqual(row["wide"], 0)
        row = self.forward(129, [(1, 150)])
        self.assertEqual((row["wide"], row["finger_interior"]), (1, 0))

    def test_many_misses_in_one_gap(self):
        for n in (1, 2, 8, 64):
            p = self.forward(3, [(1, 101+i) for i in range(n)])
            self.assertEqual((p["fixed_interior"], p["dynamic_interior"], p["finger_interior"]),
                             (n, n, 1))
            self.assertEqual((p["finger_comparisons"], p["finger_probes"]), (n+1, 1))

    def test_two_suspended_lists(self):
        row = self.forward(3, [(1, 2), (1, 3), (2, 150), (3, 150)])
        self.assertEqual(row["finger_interior"], 2)
        row = self.forward(3, [(1, 2), (1, 3), (2, 200), (3, 200)])
        self.assertEqual((row["accepted"], row["issued"], row["fixed_interior"]), (2, 1, 2))
        self.assertEqual((row["dynamic_interior"], row["finger_interior"]), (1, 1))

    def test_upper_endpoint(self):
        p = self.forward(128, [(1, 12800), (1, 12801)])
        self.assertEqual((p["finger_boundary"], p["finger_empty"]), (1, 1))
        self.assertEqual((p["accepted"], p["issued"], p["mass"]), (1, 1, 1))

    def test_rejected_alias_crosses_selected_id(self):
        arcs = [(5, i) for i in (1, 2, 7, 9)] + [(4, i) for i in (2, 9)] + [(9, 10)]
        path = self.binary.with_suffix(".bin")
        for rev, policy in enumerate(("Forward", "Reverse")):
            model.guard.write(sorted((v, 11, u) if rev else (u, 11, v) for u, v in arcs), path)
            q = dict(predicate=11, left=[(7 if rev else 5, 2)], right=[(5 if rev else 7, 3)])
            row = model.decode(model.guard.execute(self.binary, path, "role", q))["Marks", policy, 0]
            self.assertEqual((row["raised"], row["crossed"], row["closed"]), (1, 1, 0))
            self.assertEqual((row["failed"], row["aliases"], row["mass"]), (1, 1, 6))

    def test_two_full_pending_words(self):
        path = self.binary.with_suffix(".bin")
        graph, left, right = [], [], []
        for i in range(1, 129):
            # All three share incoming edges, both selected terms follow the minimum.
            x, y = i + 200, i + 400
            graph.extend((s, p, z) for s, p in ((201, 11), (6000+i, 12)) for z in (i, x, y))
            graph.append((x, 13, 7000+i))
            left.append((x, 1))
            right.extend(((x, 1), (y, 1)))
        model.guard.write(sorted(graph), path)
        request = dict(predicate=11, left=left, right=right)
        cases = model.decode(model.guard.execute(self.binary, path, "role", request))
        for mode, ends in (("Group", 0), ("Marks", 128)):
            row = cases[mode, "Forward", 1]
            self.assertEqual((row["mass"], row["collisions"], row["wide"]), (383, 128, 0))
            self.assertEqual((row["target_slots"], row["raised"]), (256, 256))
            self.assertEqual((row["crossed"], row["closed"], row["open"]), (256-ends, ends, 0))
            if mode == "Group":
                self.assertEqual((row["leaders"]+row["aliases"], row["failed"]), (384, 382))

    def test_smaller_bracket_can_be_slower(self):
        def cost(row, arm):
            return row[arm+"_comparisons"] + row[arm+"_probes"]

        for n in (1, 4, 20, 64):
            links = [(1, i+2) for i in range(n)]
            repeated = [(v, 300) for _, v in links]
            row = self.forward(5, links+repeated+[(1, 100)])
            self.assertEqual(cost(row, "dynamic")-cost(row, "fixed"), n)
            row = self.forward(5, links+repeated+[(v, 150) for _, v in links])
            self.assertEqual(cost(row, "finger")-cost(row, "dynamic"), n)
