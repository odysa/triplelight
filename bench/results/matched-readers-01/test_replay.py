"""Negative controls and independent arithmetic checks for the frozen timing projections."""

from collections import Counter
import copy
import gzip
import hashlib
import json
from pathlib import Path
import shutil
from statistics import median
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import a119
import b126
import replay
from common import ROOT, load, paired


class Boundary(unittest.TestCase):
    def test_cannot_reseal_an_altered_archive(self):
        with TemporaryDirectory() as t:
            folder = Path(t) / "data"
            shutil.copytree(ROOT / "data", folder)
            f = folder / "A119.json.gz"
            d = load("A119", folder)
            d["batches"][0][5] += 1
            f.write_bytes(gzip.compress(json.dumps(d).encode(), mtime=0))
            with self.assertRaisesRegex(ValueError, "digest mismatch for A119"):
                load("A119", folder)
            idx = folder / "index.json"
            obj = json.loads(idx.read_bytes())
            obj["files"][f.name] = hashlib.sha256(f.read_bytes()).hexdigest()
            idx.write_text(json.dumps(obj, sort_keys=True, separators=(",", ":")) + "\n")
            with self.assertRaisesRegex(ValueError, "digest mismatch for index"):
                load("A119", folder)

    def test_denominator_zero_and_ties(self):
        d = paired([1] * 6, [0, 1, 1, 1, 1, 2])
        self.assertIsNone(d["paired_median"])
        self.assertIsNone(d["total_ratio"])
        self.assertEqual((d["wins"], d["losses"], d["ties"]), (1, 1, 4))
        d = paired([1, 1, 1, 3, 3, 301], [2] * 6)
        self.assertEqual(d["paired_median"], 1)
        self.assertEqual(d["delta"], 298)
        with self.assertRaisesRegex(ValueError, "six matched"):
            paired([1] * 5, [1] * 6)


class Readers(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data, cls.pairs = replay.replay("A119")

    def test_all_processes_pass_within_scope(self):
        self.assertEqual(self.data["decision"]["decision"], "further testing only")
        self.assertEqual(len(self.data["processes"]), 74)
        self.assertEqual(sum(t[2] * t[3] for t in self.data["batches"]), 9802764)
        self.assertEqual(len(self.pairs), 2496)
        self.assertEqual(len(self.data["tails"]), 148)
        for p in ("compact", "expanded"):
            primary = {
                x["metric"]: x
                for x, y in self.pairs
                if x["graph"] == p and x["arm"] == "A118" and x["baseline"] == "A117"
            }
            self.assertEqual(primary["seek/o/0/actual"]["wins"], 6)
            self.assertEqual(primary["seek/o/0"]["wins"], 6)

    def test_wrong_candidate_or_timing(self):
        for field, value in ((0, "query.0.compact.1.A118"), (1, "mixed"), (3, 0), (5, 0)):
            d = dict(self.data, batches=list(self.data["batches"]))
            d["batches"][0] = list(d["batches"][0])
            d["batches"][0][field] = value
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "A assignment"):
                a119.reconstruct(d)
        d = dict(self.data, processes=copy.deepcopy(self.data["processes"]))
        d["processes"][2]["groups_paid_ns"] += 1
        with self.assertRaisesRegex(ValueError, "reader stages"):
            a119.reconstruct(d)

    def test_coverage_and_eligibility(self):
        d = dict(self.data, coverage=copy.deepcopy(self.data["coverage"]))
        d["coverage"]["compact"]["pressure_same_hit_r/pos/2/pos"][-1] += 1
        with self.assertRaisesRegex(ValueError, "pressure reversal"):
            a119.reconstruct(d)
        d = dict(self.data, attempts=["complete"])
        with self.assertRaisesRegex(ValueError, "attempt roster"):
            a119.replay(d)
        d = dict(self.data, tails=self.data["tails"][:-1])
        with self.assertRaises(ValueError):
            a119.replay(d)

    def test_group_costs_survive_arm_total_attack(self):
        d = dict(self.data, batches=copy.deepcopy(self.data["batches"]))
        d["batches"][0][-1] += 500
        d["batches"][1][-1] -= 500
        with self.assertRaisesRegex(ValueError, "normalized_cost"):
            a119.replay(d)

    def test_gate_excludes_pressure_but_keeps_primary_tails(self):
        def change(metric):
            rows = [
                (
                    dict(r, gm=1.6)
                    if (r["graph"], r["arm"], r["baseline"], r["metric"])
                    == ("compact", "A118", "A117", metric)
                    else r,
                    d,
                )
                for r, d in self.pairs
            ]
            return a119.decision(rows)["compact"]

        self.assertTrue(change("cell/pressure_cross_zero_r/pso/2/pso")["qualified"])
        self.assertEqual(change("cell/scan/pso/2/-")["reasons"], ["tail:cell/scan/pso/2/-"])

    def test_pressure_scope_and_sign(self):
        by_graph = Counter()
        main = []
        for row, _ in self.pairs:
            if (
                row["arm"] == "A118"
                and row["baseline"] == "Auto"
                and row["metric"].startswith("cell/pressure_")
            ):
                if row["metric"].endswith("/pos") and row["gm"] > 1:
                    by_graph[row["graph"]] += 1
            if row["baseline"] == "A117" and row["metric"].startswith("cell/") and row["over_1p5"]:
                main.append(row)
        self.assertEqual(by_graph, {"compact": 12, "expanded": 12})
        self.assertEqual(len(main), 5)
        self.assertEqual(sum("pressure" in r["metric"] for r in main), 2)
        self.assertTrue(all(r["gm"] < 1.5 for r in main))

    def test_independent_source_and_normalized_pressure_sums(self):
        for row, pair in self.pairs:
            if row["metric"] not in ("mixed", "pressure"):
                continue
            for arm, key in ((row["arm"], "candidate_sum"), (row["baseline"], "control_sum")):
                raw = [
                    x
                    for x in self.data["batches"]
                    if x[0].endswith("." + arm)
                    and row["graph"] in x[0]
                    and (
                        x[1] == "mixed"
                        if row["metric"] == "mixed"
                        else x[1].startswith("pressure_") and x[1] != "pressure_warm"
                    )
                ]
                self.assertEqual(len(raw), 6 if row["metric"] == "mixed" else 144)
                self.assertEqual(pair[key], sum(x[-1] / x[3] for x in raw))


class Bodies(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data, cls.pairs = replay.replay("B126")

    def test_schedule_and_reversed_calls(self):
        for index, field, value, reason in (
            (0, 0, 1, "schedule"),
            (1, 2, "role", "schedule"),
            (2, 4, [], "stages"),
        ):
            d = copy.deepcopy(self.data["cases"][0]["runs"])
            d[index][field] = value
            with self.assertRaisesRegex(ValueError, reason):
                b126.clocks(d)
        d = copy.deepcopy(self.data["cases"][3])
        d["oracle"]["right_rf"] = [128, 0, 0]
        with self.assertRaisesRegex(ValueError, "reversed kernel|hit and miss"):
            b126.workload(d["oracle"], b126.PLAN["bsbm-fr"])

    def test_warm_up_preserved_but_excluded(self):
        case = self.data["cases"][0]
        series = case["runs"]
        self.assertEqual(len(series), 21)
        with self.assertRaisesRegex(ValueError, "B turns"):
            b126.clocks(series[3:])
        # Directly reconstruct launch-order clocks without the report reducer.
        for c in self.data["cases"]:
            by_arm = {
                a: [sum(r[3]) + sum(ns for _, ns in r[4]) for r in c["runs"] if r[0] != 0 and r[2] == a]
                for a in b126.ARMS
            }
            for base in ("role", "flip"):
                expected = median(x / y for x, y in zip(by_arm["trial"], by_arm[base], strict=True))
                actual = c["comparisons"]["target_pipeline_ns"][base]["paired_trial_over_control"]
                self.assertEqual(actual, expected)

    def test_decline_and_donor_costs(self):
        for case in self.data["cases"]:
            name = case["name"]
            if name in ("identity", "price", "collision"):
                self.assertEqual(case["preflight"]["trial"]["reason"], name)
                self.assertEqual(case["physical_trial_delta"], 0)
            if case["stratum"] == "donor":
                d = copy.deepcopy(case)
                d["preflight"]["trial"]["donor"] = 0
                with self.assertRaisesRegex(ValueError, "donor charge"):
                    b126.layout(d, name)
        d = copy.deepcopy(self.data["cases"][0])
        d["preflight"]["trial"]["reason"] = "price"
        with self.assertRaisesRegex(ValueError, "fallback assignment"):
            b126.layout(d, d["name"])

    def test_no_fast_unmatched_denominator(self):
        d = copy.deepcopy(self.data)
        d["cases"][0]["runs"][3][3][0] = 0
        with self.assertRaises(ValueError):
            b126.replay(d)
        d = copy.deepcopy(self.data)
        d["cases"][0]["comparisons"]["query_mix_ns"]["role"]["paired_delta_ns"] *= -1
        with self.assertRaisesRegex(ValueError, "paired_delta_ns"):
            b126.replay(d)
        d = copy.deepcopy(self.data)
        d["cases"][0]["comparisons"].pop("release")
        with self.assertRaisesRegex(ValueError, "metrics"):
            b126.replay(d)

    def test_all_strata_and_cost_reversals(self):
        main = [(x, y) for x, y in self.pairs if x["stratum"] == "main"]
        self.assertEqual(len(main), 3 * 25 * 2)
        for name in ("bsbm-primary", "lubm-a", "lubm-b"):
            for base in ("role", "flip"):
                d = {x["metric"]: y for x, y in main if x["case"] == name and x["baseline"] == base}
                self.assertEqual(d["query_mix_ns"]["wins"], 6)
                self.assertEqual(d["target_pipeline_ns"]["losses"], 6)
                self.assertEqual(d["construction_ns"]["losses"], 6)
                self.assertEqual(d["checked_open_ns"]["wins"], 0 if base == "role" else 6)
                self.assertEqual(sum(d[k]["paired_median"] > 1 for k in b126.KERNELS), 8)

    def test_full_cost_of_empty_kernels(self):
        for c in self.data["cases"]:
            support = list(b126.support_groups(c))
            for base in ("role", "flip"):
                cells = {r["metric"]: p for r, p in support if r["baseline"] == base}
                delta = {k: p["delta"] if p else 0 for k, p in cells.items()}
                (complete,) = [
                    p
                    for r, p in self.pairs
                    if r["case"] == c["name"] and r["metric"] == "query_mix_ns" and r["baseline"] == base
                ]
                self.assertEqual(complete["delta"], delta["other_queries"] + delta["intersections"])
                self.assertEqual(complete["delta"], delta["mix_without_all_empty"] + delta["all_empty"])
                self.assertEqual(delta["intersections"], delta["with_hits"] + delta["all_empty"])
                self.assertEqual(cells["all_empty"] is None, c["stratum"] == "adverse")
                if c["name"] == "bsbm-fr" and base == "role":
                    self.assertEqual(complete["delta"], -7949209)
                    self.assertEqual(delta["all_empty"], -8370371)
                    self.assertEqual(delta["mix_without_all_empty"], 421162)
                if c["stratum"] == "main" and base == "flip":
                    self.assertGreater(cells["with_hits"]["paired_median"], 1)
                    self.assertLess(complete["paired_median"], 1)

    def test_setup_and_warmup_counts(self):
        w = list(replay.records("B126", self.data, self.pairs, "clocks"))
        self.assertEqual(len(w), 4851)
        self.assertEqual(sum(not r["scored"] for r in w), 693)
        self.assertTrue(all(r["elapsed_ns"] > 0 for r in w))
        self.assertEqual(sum(ns == 0 for c in self.data["cases"] for ns in c["preflight"]["COMPANION"]), 2)
        self.assertEqual(
            sum(n for c in self.data["cases"] for n, h, r in c["oracle"].values()) * 18, 510228
        )


if __name__ == "__main__":
    unittest.main()
