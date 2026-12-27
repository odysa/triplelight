"""Offline checks of the recorded five-arm comparison and the paired estimates."""

import unittest
from collections import Counter
from copy import deepcopy
from itertools import permutations
from statistics import median

import replay
from first_stats import ARMS, diagnostics, summarize


class FirstTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry, cls.rows, cls.pilot = replay.load()
        cls.measured, cls.summary = replay.verify(cls.registry, cls.rows, cls.pilot)
        cls.panels = cls.registry["control"]["plan"]
        cls.extra = diagnostics(cls.rows, cls.measured, cls.panels, cls.summary)

    def test_coverage(self):
        self.assertEqual(Counter(r["phase"] for r in self.rows), {"calibration": 275, "scored": 2750})
        self.assertEqual(Counter(r["phase"] for r in self.pilot), {"pilot01": 40, "pilot02": 40})
        self.assertEqual(Counter(r["process"]["status"] for r in self.pilot), {"failed": 40, "ok": 40})
        self.assertEqual(len(self.summary), 59)
        self.assertFalse(any(group["excluded"] for group in self.summary.values()))
        self.assertEqual(replay.digest(self.measured), replay.CALLS)
        self.assertEqual(replay.digest(self.summary), replay.SUMMARY)

    def test_schedule(self):
        orders = {}
        for block, label, arm in self.registry["plan"]["slots"]:
            if block:
                orders.setdefault((block, label), []).append(arm)
        for name in self.panels:
            selected = [orders[b, name] for b in range(1, 11)]
            for position in zip(*selected, strict=True):
                self.assertEqual(Counter(position), {arm: 2 for arm in ARMS})
            adjacent = Counter(pair for row in selected for pair in zip(row, row[1:]))
            self.assertEqual(adjacent, {pair: 2 for pair in permutations(ARMS, 2)})

    def test_weighted_positive_distance(self):
        # Repeated endpoints, zero weights, and a nonempty return to a source.
        packet = dict(
            outer="left",
            left=[[7, 2], [7, 0], [10, 3]],
            right=[[7, 4], [7, 2], [15, 8]],
            distance=[[3, 3, 0], [3, 3, 0], [0, 0, 2]],
            positive=36,
            pairs=5,
        )
        self.assertEqual(replay.positive_mass(packet, replay.digest(packet), "example"), 36)
        packet["distance"][0][2] = 1
        with self.assertRaisesRegex(ValueError, "weighted answer"):
            replay.positive_mass(packet, replay.digest(packet), "example")

    def test_request_and_oracle_pins(self):
        reg = deepcopy(self.registry)
        reg["packets"]["role-skew"]["left"].reverse()
        with self.assertRaisesRegex(ValueError, "query digest"):
            replay.check_plan(reg)
        reg = deepcopy(self.registry)
        reg["control"]["plan"]["joint-citations"]["expected"]["guarded"]["mass"] += 1
        with self.assertRaisesRegex(ValueError, "historical oracle"):
            replay.check_plan(reg)
        reg = deepcopy(self.registry)
        reg["prices"]["joint-citations"]["prices"]["First"]["forward"] += 1
        with self.assertRaisesRegex(ValueError, "independent price"):
            replay.check_plan(reg)

    def test_oracle_format(self):
        packet = self.registry["packets"]["role-support"]
        self.assertEqual(replay.oracle_input(packet, "role"), b"0 0 1 0 1 1 519 1")
        output = replay.oracle_output(self.registry["prices"]["role-support"])
        self.assertEqual(output.splitlines()[2], b"First Meeting 0 1 1 0 1 1 1 1 1 1 0 0 0 0 1 1")

    def test_failed_pilot_is_preserved(self):
        bad = deepcopy(self.pilot[:40])
        self.assertEqual(bad[0]["process"]["slot"], self.pilot[40]["process"]["slot"])
        bad[0]["stderr"] = ""
        with self.assertRaisesRegex(ValueError, "rejected pilot"):
            replay.check_rows(self.registry, bad, "pilot01")

    def test_registered_work(self):
        for part, marks, first, fx_wins in (("role", 637228, 166624, 10), ("joint", 641082, 168290, 3)):
            group = self.summary["ordinary/" + part]
            for arm in ("GX", "IX"):
                self.assertEqual(group["events"][arm]["blocks"], [marks] * 10)
            for arm in ("F", "FX"):
                self.assertEqual(group["events"][arm]["blocks"], [first] * 10)
            self.assertEqual(group["count_ns"]["IX/FX"]["wins"], fx_wins)
            self.assertEqual(group["count_ns"]["raw/FX"]["wins"], 10)
            self.assertGreater(group["peak_records"]["FX"]["median"], group["peak_records"]["IX"]["median"])
            self.assertIsNone(group["activated"]["raw/F"])
        self.assertNotIn("meeting_probes", self.measured[0])
        self.assertIn("meeting_probes", self.measured[1])
        self.assertNotIn("meeting_probes", self.summary["ordinary/role"])

    def test_capture_mutations(self):
        cases = [
            (0, "phase", "scored", "assignment"),
            (0, "process.status", "timeout", "process"),
            (0, "worker.mass", "99", "oracle"),
            (2, "worker.search.events", [2, 0], "oracle"),
            (2, "worker.learning.probes", 1, "work without table"),
            (2, "worker.search.alias_reads", 1, "deliveries|changed search"),
            (4, "worker.gaps.direct_heads", 1, "role gap"),
            (4, "worker.first.repeated_heads", 1, "changed search"),
            (132, "worker.learning.hits", 500000, "probes"),
            (133, "worker.search.events", [292024, 292024], "oracle"),
            (134, "worker.learning.requested", ["reciprocal", 1], "request"),
            (134, "worker.learning.unique", 1, "singleton"),
            (134, "worker.learning.bytes", 131073, "capacity"),
            (134, "worker.search.peak_records", 90294, "First budget"),
            (273, "worker.gaps.direct_heads", 1, "joint heads"),
            (274, "worker.gaps.probes", 1, "joint alias work"),
            (275, "worker.ns", 0, "clock"),
            (1927, "worker.ns", self.rows[1927]["worker"]["ns"] + 1, "capture seal"),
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

    def test_paired_sums(self):
        for part, expected in (("role", 1.0943), ("joint", 1.1059)):
            name = "ordinary/" + part
            totals = {b: Counter() for b in range(1, 11)}
            for row in self.rows:
                p = row["process"]
                panel = self.panels[p["panel"]]
                if p["block"] and panel["family"] == "ordinary" and panel["partition"] == part:
                    totals[p["block"]][p["arm"]] += row["worker"]["ns"]
            values = [v["raw"] / v["FX"] for v in totals.values()]
            self.assertEqual(self.summary[name]["count_ns"]["raw/FX"]["blocks"], values)
            self.assertEqual(round(median(values), 4), expected)

    def test_incomplete_and_outlier_handling(self):
        for cut in (self.rows[:-1], self.rows + self.rows[:1]):
            with self.assertRaisesRegex(ValueError, "inventory"):
                replay.check_rows(self.registry, cut)
        calls = {(r["panel"], r["arm"], r["block"]): r for r in self.measured if r["block"]}
        calls["joint-skew", "FX", 1] = {"status": "timeout"}
        sub = summarize(calls, ["joint-skew", "joint-citations"])
        self.assertEqual(sub["excluded"], ["joint-skew"])
        self.assertEqual(sub["included"], ["joint-citations"])
        self.assertEqual(self.extra["largest_wall_minus_cpu_seconds"][0][1], 1927)
        self.assertEqual(self.summary["joint-citations"]["count_ns"]["raw"]["blocks"][6], 618881125)
        for part, wins in (("role", 9), ("joint", 10)):
            item = self.extra["subsets"]["ordinary/" + part]
            self.assertEqual(item["remaining"]["count_ns"]["raw/FX"]["wins"], wins)
            self.assertEqual(len(item["one_per_image"]["included"]), 5)


if __name__ == "__main__":
    unittest.main()
