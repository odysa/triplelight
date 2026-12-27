"""Independent coverage and mutation tests for the recorded experiment."""

import unittest
from collections import Counter
from copy import deepcopy
from itertools import permutations
from statistics import median

import replay
from memo_stats import ARMS, diagnostics, summarize


class ReplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry, cls.rows, cls.pilot = replay.load()
        cls.measured, cls.summary = replay.verify(cls.registry, cls.rows, cls.pilot)
        cls.panels = cls.registry["control"]["plan"]

    def test_populations(self):
        self.assertEqual(Counter(r["phase"] for r in self.rows), {"calibration": 275, "scored": 2750})
        self.assertEqual(Counter(r["phase"] for r in self.pilot), {"pilot": 30})
        self.assertEqual(len(self.summary), 59)
        self.assertFalse(any(group["excluded"] for group in self.summary.values()))
        self.assertEqual(replay.digest(self.measured), replay.CALLS)
        self.assertEqual(replay.digest(self.summary), replay.SUMMARY)

    def test_schedule(self):
        slots = self.registry["plan"]["slots"]
        orders = {}
        for block, label, arm in slots:
            if block:
                orders.setdefault((block, label), []).append(arm)
        for name in self.panels:
            selected = [orders[b, name] for b in range(1, 11)]
            for position in zip(*selected, strict=True):
                self.assertEqual(Counter(position), {arm: 2 for arm in ARMS})
            pairs = Counter(pair for row in selected for pair in zip(row, row[1:]))
            self.assertEqual(pairs, {pair: 2 for pair in permutations(ARMS, 2)})

    def test_requests(self):
        reg = deepcopy(self.registry)
        reg["packets"]["role-skew"]["left"].reverse()
        with self.assertRaisesRegex(ValueError, "baseline"):
            replay.check_plan(reg)
        reg = deepcopy(self.registry)
        reg["control"]["plan"]["role-citations"]["expected"]["guarded"]["mass"] += 1
        with self.assertRaisesRegex(ValueError, "historical oracle"):
            replay.check_plan(reg)

    def test_capture_mutations(self):
        cases = [
            (0, "phase", "scored", "assignment"),
            (0, "process.status", "timeout", "process"),
            (0, "worker.mass", "99", "oracle"),
            (2, "worker.search.events", [2, 0], "oracle"),
            (2, "worker.learning.probes", 1, "work without table"),
            (2, "worker.selection.comparisons", 100, "policy changed"),
            (132, "worker.learning.span_hits", 1, "span"),
            (133, "worker.learning.requested", ["reciprocal", 1], "request"),
            (133, "worker.learning.unique", 1, "singleton"),
            (134, "worker.learning.hits", 500000, "probes"),
            (134, "worker.learning.declined", True, "capacity"),
            (134, "worker.learning.bytes", 131073, "capacity"),
            (134, "worker.learning.deliveries", 0, "deliveries"),
            (275, "worker.ns", 0, "clock"),
            (2644, "worker.ns", self.rows[2644]["worker"]["ns"] + 1, "capture seal"),
        ]
        for slot, path, replacement, reason in cases:
            with self.subTest(slot=slot, path=path):
                rows = self.rows.copy()
                rows[slot] = deepcopy(rows[slot])
                target = rows[slot]
                *fields, key = path.split(".")
                for field in fields:
                    target = target[field]
                target[key] = replacement
                with self.assertRaisesRegex(ValueError, reason):
                    replay.check_rows(self.registry, rows)

    def test_counts_and_budget(self):
        for part in ("role", "joint"):
            for family, size, activations in (("ordinary", 13, 1), ("supplemental", 10, 3)):
                group = self.summary[family + "/" + part]
                self.assertEqual(len(group["included"]), size)
                for arm in ("R", "X", "S"):
                    self.assertEqual(group["activated"][arm]["blocks"], [activations] * 10)
                    self.assertEqual(group["declined"][arm]["blocks"], [0] * 10)
                    self.assertEqual(group["events"][arm], group["events"]["SG"])
                self.assertIsNone(group["hits"]["raw/SG"])
        role = self.summary["ordinary/role"]
        self.assertEqual(role["bytes"]["S"]["blocks"], [55540] * 10)
        self.assertEqual(role["header_bytes"]["S"]["blocks"], [369768] * 10)

    def test_paired_sums(self):
        scored = [v for v in self.measured if v["block"] > 0]
        group = self.summary["ordinary/role"]
        ratios = []
        for b in range(1, 11):
            sums = Counter()
            for v in scored:
                if v["panel"] in group["included"] and v["block"] == b:
                    sums[v["arm"]] += v["count_ns"]
            ratios.append(sums["raw"] / sums["S"])
        self.assertEqual(median(ratios), group["count_ns"]["raw/S"]["median"])
        self.assertEqual(group["count_ns"]["raw/S"]["wins"], 7)
        self.assertEqual(group["count_ns"]["SG/S"]["wins"], 10)

    def test_incomplete_and_outlier_handling(self):
        for cut in (self.rows[:-1], self.rows + self.rows[:1]):
            with self.assertRaisesRegex(ValueError, "inventory"):
                replay.check_rows(self.registry, cut)
        calls = {(r["panel"], r["arm"], r["block"]): r for r in self.measured if r["block"]}
        calls["role-skew", "S", 1] = {"status": "timeout"}
        sub = summarize(calls, ["role-skew", "role-citations"])
        self.assertEqual(sub["excluded"], ["role-skew"])
        self.assertEqual(sub["included"], ["role-citations"])
        extra = diagnostics(self.rows, self.measured, self.panels, self.summary)
        self.assertEqual(extra["largest_wall_minus_cpu_seconds"][0][1], 2644)
        self.assertEqual(self.summary["role-compact-neighbors"]["count_ns"]["X"]["blocks"][8], 5141916)
        for key, test in extra["subsets"].items():
            self.assertEqual(test["remaining"]["count_ns"]["raw/S"]["wins"], 0, key)


if __name__ == "__main__":
    unittest.main()
