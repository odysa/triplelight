"""Check reproduction and force mistakes in pairing, units and coverage."""

import argparse
import copy
from fractions import Fraction
import json
from pathlib import Path
import runpy
import unittest

HERE = Path(__file__).resolve().parent
A = runpy.run_path(str(HERE / "replay.py"))
R = A["R"]
layouts = HERE.parent


class Arithmetic(unittest.TestCase):
    def test_nearest_rank_includes_zero(self):
        stats = A["nearest"](range(100))
        self.assertEqual((stats["zero"], stats["p50"], stats["p95"], stats["p99"]), (1, 49, 94, 98))
        self.assertEqual(A["nearest"]([1, 2, 3])["p99"], 3)

    def test_unknown_ratio_holds_instead_of_silently_dropping_a_pair(self):
        for x, y in [([1] * 7 + [0], [3] * 8), ([1] * 8, [3] * 7 + [0])]:
            r = A["paired"](x, y, A["CELL"])
            self.assertEqual((r["verdict"], r["pairs"], r["ratio"]), ("hold", 7, None))

    def test_eight_blocks_required(self):
        with self.assertRaisesRegex(ValueError, "incomplete matched"):
            A["paired"]([1] * 7, [1] * 7, A["CELL"])

    def test_exact_boundary_and_minimum_wins(self):
        f = A["paired"]
        self.assertEqual(f([95] * 8, [100] * 8, A["PERF"], 6)["verdict"], "pass")
        self.assertEqual(f([80] * 5 + [110] * 3, [100] * 8, A["PERF"], 6)["verdict"], "hold")
        self.assertEqual(f([3] * 8, [2] * 8, A["CELL"])["verdict"], "pass")
        # A floating-point comparison would round a failing ratio down to the limit.
        x, y = 3 * 10**17 + 1, 2 * 10**17
        self.assertEqual(x / y, 1.5)
        self.assertEqual(f([x] * 8, [y] * 8, A["CELL"])["verdict"], "hold")

    def test_observed_rows_are_witnesses(self):
        key = [1, 2, 3]
        probes = [
            ("seek", "SPO", key, key),
            ("scan", "SPO", key, key + [4, 2, 5]),
            *((f"prefix{i}", "SPO", key, [1]) for i in (1, 2, 3)),
            ("at", "SO", [0, 1], [4, 5]),
            ("lower", "SO", [0, 4, 5], [1]),
            ("intersection", "S", [0, R["END"], 0, 3, 0, 3], [1]),
        ]
        observed = R["observed_answers"]
        self.assertEqual(observed(probes, [2], 5), 2)
        for i, wrong in ((0, [4, 2, 5]), (1, key), (2, [0]), (4, [0]), (6, [0]), (7, [0])):
            changed = probes.copy()
            changed[i] = (*probes[i][:3], wrong)
            with self.subTest(probe=i), self.assertRaises(ValueError):
                observed(changed, [2], 5)

        # Each supplied position is feasible in isolation when eight rows are
        # unknown. A smaller key still cannot appear after a larger one.
        with self.assertRaisesRegex(ValueError, "rank differences"):
            observed(probes + [("at", "SO", [0, 7], [1, 3])], [10], 5)

    def test_rank_and_presence_checks(self):
        with self.assertRaisesRegex(ValueError, "unordered"):
            R["request"]("scan", "SPO", "sentinel", [0, 0, 0], [1, 2, 3, 1, 2, 3])
        with self.assertRaisesRegex(ValueError, "wrong filter order"):
            R["request"](
                "intersection", "S", "type then advisor full", [0, R["END"], 0, 2, 7, 3], [0]
            )
        with self.assertRaisesRegex(ValueError, "empty prefix"):
            R["request"]("prefix0", "SOP", "empty", [0, 0, 0], [1])
        self.assertFalse(R["request"]("seek", "PSO", "sentinel", [R["END"]] * 3, []))
        self.assertIsNone(R["request"]("lower", "OS", "role 0 direct", [0, 2, 3], [4]))


class Projection(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.study = A["independent_clocks"](HERE, layouts)
        cls.result = A["report"](cls.study)

    def test_all_results(self):
        self.assertEqual(self.result, json.loads((HERE / "results.json").read_text()))
        s = self.result["summary"]
        self.assertEqual(s["checked_answers"], 1_162_752)
        self.assertEqual(s["preflight_answers"], 18_168)
        self.assertEqual(s["failures"], dict(standalone=0, pages=15, grouped=1))
        self.assertEqual((s["primary"], s["incremental"]), ("HOLD", "HOLD"))
        self.assertEqual((s["gates"], s["descriptive"]), (774, 3))

    def test_every_cell_and_integer_counterexample(self):
        cells = self.study["tests"]
        self.assertTrue(all(row["pairs"] == 8 for row in cells.values()))
        item = cells["pages", "tail/order/prefix1/PSO"]
        x = [1042, 1042, 2667, 1083, 1042, 1125, 1041, 2625]
        y = [416, 416, 875, 833, 1125, 792, 958, 292]
        self.assertEqual((item["candidate"], item["reference"]), (x, y))
        wrong = A["median"](x) / A["median"](y)
        self.assertEqual(wrong, Fraction(17, 13))
        self.assertLess(wrong, A["CELL"])
        self.assertGreater(item["ratio"], A["CELL"])
        self.assertEqual(item["verdict"], "hold")
        self.assertEqual(item["per_block"], 300)
        span = A["exclusion_range"](item)
        self.assertTrue(span[0] < 1.5 < span[1])

    def test_batch_wins_cannot_override_margin(self):
        item = self.study["tests"]["grouped", "batch"]
        self.assertEqual(item["wins"], 8)
        self.assertGreater(item["ratio"], A["PERF"])
        self.assertEqual(item["verdict"], "hold")
        self.assertEqual(item["per_block"], 18_168)

    def test_overlap_is_preserved(self):
        groups = self.study["groups"]
        self.assertEqual(groups["op/prefix0"], groups["family/prefix0/empty"])
        self.assertEqual(groups["op/prefix0"], groups["presence/prefix0/1"])
        self.assertEqual(len(groups["order/prefix0/SPO"]), 1)
        info = self.result["sensitivity"]["pages"]
        self.assertEqual(info["request_ids_in_failing_cells"], 330)
        self.assertEqual(info["distinct_failing_cell_tests"], 13)
        self.assertEqual(info["failing_cells_by_limit"]["2.0"], 5)

    def test_zeros_and_separate_clocks(self):
        m = self.result["medians"]
        self.assertEqual(sum(m[a][p]["zeros"] for a in m for p in ("first", "warm")), 225)
        for layout in A["ARMS"]:
            for b in A["BLOCKS"]:
                row = self.study["procs"][layout, b]
                self.assertEqual(row["batch"], sum(row[f"sweep{i}_ns"] for i in range(4)))
                self.assertEqual(row["open"], row["read_ns"] + row["validate_ns"] + row["drop_ns"])
                self.assertGreater(row["query_wall_ns"], row["batch"] + row["open"])

    def test_process_mutations(self):
        source = self.study["procs"]["shared", 0]
        for key, bad in [
            ("position", 1),
            ("index_bytes", 1),
            ("retained_bytes", 1),
            ("warm_calls", 1),
            ("checked_answers", 1),
            ("memory_peak_rss", 0),
            ("rss_live", 0),
            ("sweep3_ns", 0),
        ]:
            with self.subTest(column=key), self.assertRaises(ValueError):
                R["validate_process"](dict(source, **{key: bad}), "shared", self.study["storage"])

    def test_storage_identity(self):
        prices = self.study["storage"]
        self.assertEqual(prices["shared"], (1_160_834, 1_654_266, 15_746_336))
        self.assertEqual(prices["grouped"][0] - prices["shared"][0], 21_313)
        self.assertTrue(all(combined - wire == 14_585_502 for wire, _, combined in prices.values()))

    def test_all_layouts_use_same_number_of_seeks_for_two_regressions(self):
        self.assertEqual(self.study["observed"], 6130)
        self.assertEqual(len(self.study["paths"]), 4 * 1152)
        for label, leaps in (("advisor then type full", 151), ("type then advisor full", 203)):
            key = "family/intersection/" + label
            ids = self.study["groups"][key]
            self.assertEqual(len(ids), 32)
            self.assertEqual(self.study["tests"]["pages", key]["verdict"], "hold")
            for a in A["ARMS"]:
                paths = [self.study["paths"][a, i] for i in ids]
                self.assertEqual({p["fallback"] for p in paths}, {1})
                self.assertEqual({p["leaps"] for p in paths}, {leaps})

    def test_request_weighting(self):
        counts = self.result["summary"]["effective_calls"]
        self.assertEqual(counts, {"ordered": 4252, "commuted": 4156})
        for ids in self.study["identities"].values():
            self.assertEqual(sorted(v for group in ids for v in group), list(range(4542)))
        axes = self.result["pages_by_order"]
        self.assertEqual(set(axes), set(R["ORDERS"]))
        self.assertTrue(all(x["scan"] > 1 and x["seek"] < 1 for x in axes.values()))

    def test_primary_and_incremental_can_diverge(self):
        changed = copy.deepcopy(self.study["tests"])
        changed["grouped", "batch"]["verdict"] = "pass"
        s = A["report"](dict(self.study, tests=changed))["summary"]
        self.assertEqual((s["primary"], s["incremental"]), ("HOLD", "STUDY"))


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--layouts", type=Path, default=HERE.parent)
    layouts = cli.parse_args().layouts
    unittest.main(argv=["test_timing.py"], verbosity=2)
