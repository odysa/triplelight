"""A skipped registration can provide the decisive direct clock in either orientation."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from . import role_leaders as oracle


class LeaderPrices(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.work = TemporaryDirectory()
        cls.addClassCleanup(cls.work.cleanup)
        cls.binary = Path(cls.work.name) / "leaders"
        oracle.compile_profiler(cls.binary)

    def test_clock(self):
        arcs = [(5, i) for i in (1, 2, 7, 9)] + [(4, i) for i in (2, 9)] + [(9, 10)]
        path = self.binary.with_suffix(".bin")
        for reverse, policy in enumerate(("Forward", "Reverse")):
            oracle.guard.write(sorted((v, 11, u) if reverse else (u, 11, v) for u, v in arcs), path)
            q = dict(predicate=11, left=[(7 if reverse else 5, 2)], right=[(5 if reverse else 7, 3)])
            for arm in ("role", "joint"):
                rows = oracle.decode(oracle.guard.execute(self.binary, path, arm, q))
                group = rows["Group", policy, 0]
                marks = rows["Marks", policy, 0]
                for record in (group, marks):
                    self.assertEqual((record["mass"], record["ends"]), (6, 0))
                    self.assertEqual(oracle.guard.events(record), 3)
                # Full IDs deliver 1,2,7. The alias 7 belongs to the requested owner.
                self.assertEqual((group["inside_alias"], group["outside_alias"]), (1, 0))
                # Marks delivers 1,2,9. With separate roles, 9 shares its incoming
                # neighborhood with 2. The joint key distinguishes their outgoing lists.
                if arm == "role":
                    self.assertEqual(oracle.registration(marks, False), (dict(wide=False, aliases=0), 2))
                    self.assertEqual(oracle.registration(marks, True), (dict(wide=False, aliases=1), 1))
                else:
                    self.assertEqual(oracle.registration(marks, True), (dict(wide=False, aliases=0), 2))

    def test_fallback(self):
        row = dict(wide=1, inside=1, inside_alias=3, outside=2, outside_alias=5,
                   forward=9, reverse=4, ends=2)
        self.assertEqual(oracle.registration(row, True), (dict(wide=True, aliases=0), 7))
        row["ends"] += 1
        with self.assertRaises(ValueError):
            oracle.registration(row, True)
