"""Reject changes of representation, launches or aggregation under Figure 3."""

import gzip
import json
import unittest

from . import pareto


class TestFrontier(unittest.TestCase):
    def setUp(self):
        source = pareto.ROOT / "bsbm"
        self.setup = json.loads((source / "setup.json").read_bytes())
        self.study = json.loads((pareto.ROOT / "summary.json").read_bytes())["bsbm"]
        with gzip.open(source / "samples.jsonl.gz") as stream:
            self.rows = [json.loads(line) for line in stream]

    def points(self):
        return list(pareto.compare(self.setup, self.rows, self.study))

    def test_frontiers_and_repeat_sign(self):
        points = self.points()
        rows = []
        for entry in points:
            times = (*[x[0] for x in entry.launches], *[x[1] for x in entry.launches], entry.repeat)
            rows.append("| " + entry.name + " | " + " | ".join(f"{t:.3f}" for t in times) + " |")
        note = (pareto.ROOT.parents[2] / "docs/vldb/attribution.md").read_text(encoding="utf-8")
        self.assertIn("\n".join(rows), note)

        def front(cost):
            return ", ".join(p.name for p in pareto.frontier(points, cost))

        for i, key in enumerate(("first", "repeat")):
            choices = [front(lambda p: p.launches[j][i]) for j in range(2)]
            choices.append(front(lambda p: getattr(p, key)))
            self.assertIn("| " + " | ".join(choices) + " |", note)
        self.assertTrue(all(x[1] < y[1] for x, y in
                            zip(points[0].launches, points[-1].launches, strict=True)))
        self.assertLess(points[-1].repeat, points[0].repeat)
        self.assertEqual(front(lambda p: p.reads), "Filtered, Shared, Priced, Local")
        self.assertEqual(front(lambda p: p.first), "Filtered, Shared, Partial, Local")
        self.assertEqual(front(lambda p: p.repeat), "Filtered, Partial")

    def test_equal_coordinates_survive(self):
        point = self.points()[0]
        clone = point._replace(name="replica")
        slower = point._replace(first=point.first + 1)
        self.assertEqual(pareto.frontier([point, clone, slower], lambda p: p.first), [point, clone])

    def test_equal_length_dictionary_of_another_snapshot(self):
        for row in self.rows:
            if row["arm"] == "filtered" and row["kind"] == "build":
                row["files"]["dictionary.unified"]["sha256"] = "f" * 64
        with self.assertRaisesRegex(ValueError, "non-POS"):
            self.points()

    def test_unmatched_binary(self):
        self.setup["releases"]["balance"]["triplelight"] = "f" * 64
        with self.assertRaisesRegex(ValueError, "worker"):
            self.points()

    def test_restart_or_extra_reads(self):
        row = next(r for r in self.rows if r["arm"] == "filtered" and
                   r.get("mode") == "http" and r["repeat"] == 1)
        row["start"] += 1
        with self.assertRaisesRegex(ValueError, "launch"):
            self.points()
        row["start"] -= 1
        row["read_bytes"] += 4096
        with self.assertRaisesRegex(ValueError, "repeat reads"):
            self.points()
