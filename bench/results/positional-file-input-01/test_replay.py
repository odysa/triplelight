"""Check schedule, file evidence, units and failed-cell accounting without building."""
import copy
import importlib.util
import json
import math
import unittest
from pathlib import Path


HOME = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location("replay", HOME / "replay.py")
recorded = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(recorded)


class ReplayTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows, cls.obs = recorded.inputs(HOME / "records")
        cls.report = recorded.analyze(HOME / "records")

    def test_ambiguous_invocation(self):
        with self.assertRaisesRegex(SystemExit, "usage"):
            recorded.main(["other", "records"])

    def test_frozen(self):
        r = self.report
        self.assertEqual(r, json.loads((HOME / "report.json").read_bytes()))
        self.assertEqual(r["status"], {"match": 40, "build_error": 8})
        self.assertEqual(r["verified"], 40)
        self.assertEqual(r["image_bytes"], 122_944_421)
        self.assertEqual(r["bytes_per_triple"], "13.353247826673")
        self.assertEqual(len(r["cells"]), 12)
        self.assertEqual(len(r["comparisons"]), 9)

    def test_balances_and_refusals(self):
        for i in (1, 2, 4):
            runs = [v for v in self.rows if v["workers"] == i]
            self.assertEqual(len(runs), 16)
            groups = ["".join(v["arm"] for v in runs if v["block"] == j) for j in range(4)]
            self.assertEqual([sorted(s) for s in zip(*groups)], [list("ABCD")] * 4)
            pairs = [a + b for s in groups for a, b in zip(s, s[1:])]
            self.assertEqual(len(set(pairs)), 12)
        denied = [v for v in self.rows if v["status"] != "match"]
        self.assertEqual([v["sequence"] for v in denied], [2, 10, 15, 19, 29, 33, 36, 40])
        for v in denied:
            self.assertTrue(v["exit"] and v["workers"] in (2, 4) and v["arm"] == "D")
            self.assertFalse(v["verified"] or v["stops"])
        for w in (2, 4):
            self.assertNotIn("triples_per_s", self.report["cells"][f"{w}D"])
            c = self.report["comparisons"][f"{w}C/D"]
            self.assertEqual(c["blocks"], [None] * 4)
            self.assertNotIn("geomean", c)

    def test_independent_pairs(self):
        by = {(v["workers"], v["arm"], v["block"]): v for v in self.rows}
        for cell, c in self.report["cells"].items():
            v = [by[int(cell[0]), cell[1], i] for i in range(4)]
            if c["qualified"] == 4:
                self.assertAlmostEqual(4 * 9_207_080 * 1e9 / sum(t["wall_ns"] for t in v),
                                       float(c["triples_per_s"]), places=5)
                self.assertEqual(max(t["rss_B"] for t in v), c["peak_rss"])
        for name, c in self.report["comparisons"].items():
            if c["blockers"]:
                continue
            w, a, b = int(name[0]), name[1], name[3]
            x = [by[w, a, i]["wall_ns"] / by[w, b, i]["wall_ns"] for i in range(4)]
            self.assertEqual(c["regressions"], [i for i, v in enumerate(x) if v > 1])
            self.assertAlmostEqual(math.prod(x)**0.25, float(c["geomean"]), places=11)
            self.assertAlmostEqual(max(x), float(c["maximum"]), places=11)
            for i, value in enumerate(c["omit"]):
                self.assertAlmostEqual((math.prod(x) / x[i])**(1 / 3), float(value), places=11)

    def test_panel_corruption(self):
        for change in (lambda r: r.pop(2), lambda r: r.reverse(),
                       lambda r: r.__setitem__(2, r[0]), lambda r: r[1].update(arm="C"),
                       lambda r: r[0].update(workers=4), lambda r: r[0].update(block=False)):
            rows = copy.deepcopy(self.rows)
            change(rows)
            with self.assertRaises(ValueError):
                recorded.matrix(rows, self.obs)

    def test_record_corruption(self):
        for key, value in (
            ("verified", False), ("wall_ns", 0), ("process_seconds", ["-2", "1", "3"]),
            ("allocated_B", 0), ("samples", 0), ("verify_exit", None),
            ("stops", ["other"]), ("source_match", False), ("rss_B", -1),
            ("exit", 1), ("workspace_B", 0), ("non_image_B", 0),
        ):
            with self.subTest(key=key):
                row = copy.deepcopy(self.rows[0])
                row[key] = value
                row["artifacts"]["record.json"] = recorded.commitment(row)
                with self.assertRaises(ValueError):
                    recorded.record(row, self.obs[0])
        for bad in (lambda v: v["files"].pop("pos"),
                    lambda v: v["files"]["spo"].__setitem__(1, "0" * 64),
                    lambda v: v["artifacts"].pop("verification"),
                    lambda v: v["artifacts"].update(hashes="a" * 64),
                    lambda v: v.update(wall_ns=v["wall_ns"] + 1)):
            row = copy.deepcopy(self.rows[0])
            bad(row)
            with self.assertRaises(ValueError):
                recorded.record(row, self.obs[0])

    def test_partial_cell_withholds_all_blocks(self):
        rows, obs = copy.deepcopy((self.rows, self.obs))
        row = rows[1]
        rows[1] = {k: row[k] for k in ("sequence", "workers", "arm", "block")}
        rows[1]["status"] = "unissued"
        obs[1] = []
        summary = recorded.aggregate(rows, obs)
        self.assertEqual(summary["cells"]["2B"], {"blockers": [1], "qualified": 3})
        for key in ("2B/A", "2C/B"):
            self.assertEqual(summary["comparisons"][key], {"blockers": [1], "blocks": [None] * 4})
        self.assertEqual(summary["cells"]["1B"], self.report["cells"]["1B"])

    def test_stop_requires_unissued_suffix(self):
        rows, obs = copy.deepcopy((self.rows, self.obs))
        rows[2].update(stops=["timeout"], status="stopped")
        rows[2]["artifacts"]["record.json"] = recorded.commitment(rows[2])
        with self.assertRaisesRegex(ValueError, "issued after stop"):
            recorded.matrix(rows, obs)
        for i in range(3, len(rows)):
            rows[i] = {k: rows[i][k] for k in ("sequence", "workers", "arm", "block")}
            rows[i]["status"] = "unissued"
            obs[i] = []
        summary = recorded.aggregate(rows, obs)
        self.assertEqual(summary["status"], {"match": 2, "stopped": 1, "unissued": 45})
        self.assertFalse(any("geomean" in v for v in summary["comparisons"].values()))

    def test_over_cap_not_eligible(self):
        row = copy.deepcopy(self.rows[0])
        row["wall_ns"] = 180_000_000_001
        row["artifacts"]["record.json"] = recorded.commitment(row)
        self.assertFalse(recorded.record(row, self.obs[0]))


if __name__ == "__main__":
    unittest.main()
