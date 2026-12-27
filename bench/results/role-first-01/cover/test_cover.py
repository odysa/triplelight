"""Check the negative result and rejection of altered evidence."""

import copy
import unittest

import cover_replay as replay


class TestCover(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base, cls.reg, cls.rows, cls.pilot = replay.load()
        cls.measured, cls.summary = replay.verify(cls.base, cls.reg, cls.rows, cls.pilot)

    def test_complete(self):
        self.assertEqual(len(self.pilot), 40)
        self.assertEqual(len(self.measured), 3025)
        self.assertEqual(sum(not c["block"] for c in self.measured), 275)
        self.assertEqual(len(self.summary), 59)
        self.assertTrue(all(not g["excluded"] for g in self.summary.values()))

    def test_fewer_events_more_time(self):
        for group in self.summary.values():
            self.assertLess(group["count_ns"]["FX/CX"]["median"], 1)
        checks = replay.diagnostics(self.rows, self.measured, self.summary)
        for label, check in checks["groups"].items():
            group = self.summary[label]
            self.assertEqual(group["count_ns"]["FX/CX"]["wins"], 0)
            self.assertEqual(check["panel_wins"]["FX/CX"], 0)
            self.assertLess(check["remaining"]["count_ns"]["FX/CX"]["high"], 1)
            self.assertGreater(group["events"]["FX/CX"]["low"], 1)
            if label.startswith("ordinary"):
                self.assertLess(group["decoded"]["FX/CX"]["high"], 1)
                self.assertLess(group["count_ns"]["raw/CX"]["high"], 1)
            else:
                self.assertGreater(group["count_ns"]["raw/CX"]["low"], 1)

    def test_learning_scope(self):
        for arm in ("FX", "CX"):
            active = {r["panel"] for r in self.measured if r["block"] and r["arm"] == arm and r["activated"]}
            self.assertEqual(
                active, {p + "-" + n for p in ("role", "joint") for n in ("citations", "collision")}
            )

    def test_missing_pilot(self):
        with self.assertRaisesRegex(ValueError, "inventory"):
            replay.check_rows(self.base, self.reg, self.pilot[1:], pilot=True)

    def test_assignment(self):
        rows = self.rows[:]
        rows[1], rows[2] = rows[2], rows[1]
        with self.assertRaisesRegex(ValueError, "assignment"):
            replay.check_rows(self.base, self.reg, rows)

    def test_cover_constraints(self):
        for path, value, error in (
            ("process.status", "timeout", "process"),
            ("worker.projection", "First", "Cover projection"),
            ("worker.mass", "-1", "oracle"),
            ("worker.search.rounds", -1, "oracle"),
            ("worker.cover.heads", 0, "lookahead"),
            ("worker.cover.redundant", 1, "learning changed search"),
            ("worker.ns", 0, "clock"),
            ("worker.ns", 1, "capture seal"),
        ):
            with self.subTest(path=path):
                rows = self.rows[:]
                node = rows[4] = copy.deepcopy(rows[4])
                *keys, leaf = path.split(".")
                for key in keys:
                    node = node[key]
                node[leaf] = value
                with self.assertRaisesRegex(ValueError, error):
                    replay.check_rows(self.base, self.reg, rows)

    def test_zero_denominator(self):
        self.assertIsNone(self.summary["ordinary/role"]["cover_rows"]["IX/FX"])


if __name__ == "__main__":
    unittest.main()
