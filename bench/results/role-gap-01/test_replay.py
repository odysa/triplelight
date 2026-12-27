"""Offline checks of the recorded five-arm comparison and the paired estimates."""

import unittest
from collections import Counter
from copy import deepcopy
from itertools import permutations
from statistics import median

import replay
from gap_stats import ARMS, diagnostics, summarize


class GapTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry, cls.rows, cls.pilot = replay.load()
        cls.measured, cls.summary = replay.verify(cls.registry, cls.rows, cls.pilot)
        cls.panels = cls.registry["control"]["plan"]
        cls.extra = diagnostics(cls.rows, cls.measured, cls.panels, cls.summary)

    def test_coverage(self):
        self.assertEqual(Counter(r["phase"] for r in self.rows), {"calibration": 275, "scored": 2750})
        self.assertEqual(Counter(r["phase"] for r in self.pilot), {"pilot": 40})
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

    def test_requests_and_counts(self):
        reg = deepcopy(self.registry)
        reg["packets"]["role-skew"]["left"].reverse()
        with self.assertRaisesRegex(ValueError, "baseline"):
            replay.check_plan(reg)
        reg = deepcopy(self.registry)
        reg["control"]["plan"]["joint-citations"]["expected"]["guarded"]["mass"] += 1
        with self.assertRaisesRegex(ValueError, "historical oracle"):
            replay.check_plan(reg)
        for arm in ("X", "GX"):
            self.assertEqual(self.summary["ordinary/joint"]["bytes"][arm]["blocks"], [55540] * 10)
            self.assertEqual(sum(self.summary[n]["activated"][arm]["median"] for n in self.panels), 8)
            self.assertFalse(any(self.summary[n]["declined"][arm]["median"] for n in self.panels))
        self.assertIsNone(self.summary["ordinary/joint"]["gap_probes"]["SG/G"])
        self.assertEqual(self.summary["ordinary/joint"]["direct_heads"]["GX"]["blocks"], [597621] * 10)
        self.assertEqual(self.summary["ordinary/role"]["skipped_aliases"]["GX"]["blocks"], [2235] * 10)

    def test_capture_mutations(self):
        cases = [
            (0, "phase", "scored", "assignment"),
            (0, "process.status", "timeout", "process"),
            (0, "worker.mass", "99", "oracle"),
            (2, "worker.search.events", [2, 0], "oracle"),
            (2, "worker.learning.probes", 1, "work without table"),
            (2, "worker.selection.comparisons", 100, "policy selection"),
            (4, "worker.gaps.direct_heads", 1, "role gap"),
            (4, "worker.gaps.skipped_aliases", 1, "learning changed traversal"),
            (132, "worker.learning.hits", 500000, "probes"),
            (134, "worker.learning.requested", ["reciprocal", 1], "request"),
            (134, "worker.learning.unique", 1, "singleton"),
            (134, "worker.learning.bytes", 131073, "capacity"),
            (134, "worker.learning.bytes", 111080, "activation bytes"),
            (273, "worker.gaps.direct_heads", 1, "joint heads"),
            (274, "worker.gaps.probes", 1, "joint alias work"),
            (275, "worker.ns", 0, "clock"),
            (1515, "worker.ns", self.rows[1515]["worker"]["ns"] + 1, "capture seal"),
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

    def test_within_block_contrasts(self):
        # Calculate directly from worker nanoseconds, with no use of the normalized report.
        for part, wins, cross in (("role", 9, 1.0005), ("joint", 10, 1.1202)):
            name = "ordinary/" + part
            totals = {b: Counter() for b in range(1, 11)}
            for row in self.rows:
                p = row["process"]
                panel = self.panels[p["panel"]]
                if p["block"] and panel["family"] == "ordinary" and panel["partition"] == part:
                    totals[p["block"]][p["arm"]] += row["worker"]["ns"]
            interaction = [(t["SG"] / t["G"]) / (t["X"] / t["GX"]) for t in totals.values()]
            info = self.extra["contrasts"][name]
            self.assertEqual(info["interaction"]["blocks"], interaction)
            self.assertEqual(round(median(interaction), 4), cross)
            ratio = self.summary[name]["count_ns"]["raw/GX"]
            self.assertEqual(ratio["blocks"], [t["raw"] / t["GX"] for t in totals.values()])
            self.assertEqual(ratio["wins"], wins)

    def test_incomplete_and_outlier_handling(self):
        for cut in (self.rows[:-1], self.rows + self.rows[:1]):
            with self.assertRaisesRegex(ValueError, "inventory"):
                replay.check_rows(self.registry, cut)
        calls = {(r["panel"], r["arm"], r["block"]): r for r in self.measured if r["block"]}
        calls["joint-skew", "GX", 1] = {"status": "timeout"}
        sub = summarize(calls, ["joint-skew", "joint-citations"])
        self.assertEqual(sub["excluded"], ["joint-skew"])
        self.assertEqual(sub["included"], ["joint-citations"])
        self.assertEqual(self.extra["largest_wall_minus_cpu_seconds"][0][1], 1515)
        self.assertEqual(self.summary["role-citations"]["count_ns"]["GX"]["blocks"][4], 490903167)
        for part, wins in (("role", 0), ("joint", 9)):
            item = self.extra["contrasts"]["ordinary/" + part]
            self.assertEqual(item["remaining"]["count_ns"]["raw/GX"]["wins"], wins)
            self.assertEqual(len(item["one_per_image"]["included"]), 5)


if __name__ == "__main__":
    unittest.main()
