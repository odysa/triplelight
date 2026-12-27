"""Check exact replay, model boundaries, controls, sensitivity and rejection of edited receipts."""

from collections import Counter
from copy import deepcopy
from itertools import pairwise, permutations
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pages_replay as p
import page_sensitivity as checks


class Pages(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base, cls.reg, cls.rows, cls.pilot, cls.expected = inputs = p.load()
        cls.pre, cls.measured, cls.report = p.verify(*inputs)
        cls.diagnostics = checks.diagnostics(cls.rows, cls.measured, cls.report)

    def test_inventory(self):
        self.assertEqual((len(self.pre), len(self.measured)), (80, 6050))
        self.assertEqual(sum(not r["block"] for r in self.measured), 550)
        self.assertEqual(len(self.report), 59)
        self.assertEqual(len(p.RATIOS), 45)
        self.assertTrue(all(not group["excluded"] for group in self.report.values()))
        self.assertEqual(len(self.expected), 55)
        self.assertTrue(all(tuple(v) == p.ARMS for v in self.expected.values()))

    def test_each_product_is_balanced(self):
        for name in self.expected:
            places, adjacent = Counter(), Counter()
            for b in p.stats.BLOCKS:
                order = [r["arm"] for r in self.measured if r["panel"] == name and r["block"] == b]
                places.update(enumerate(order))
                adjacent.update(pairwise(order))
            self.assertEqual(places, Counter({(i, a): 1 for i in range(10) for a in p.ARMS}))
            self.assertEqual(adjacent, Counter(permutations(p.ARMS, 2)))

    def test_pilot_is_separate(self):
        self.assertEqual({r["panel"] for r in self.pre}, p.links.first.PILOT)
        altered = self.pilot[:]
        altered[0] = deepcopy(altered[0])
        altered[0]["worker"]["ns"] += 1
        with self.assertRaisesRegex(ValueError, "pilot seal"):
            p.check_rows(self.base, self.reg, altered, self.expected, pilot=True)

    def test_incomplete_product(self):
        names = self.report["ordinary/role"]["included"]
        calls = {(r["panel"], r["arm"], r["block"]): r for r in self.measured if r["block"]}
        del calls[names[0], "replace", 9]
        self.assertEqual(p.summarize(calls, names)["excluded"], names[:1])

    def test_registration_and_calls(self):
        for slot, path, value, error in (
            (0, "phase", "pilot", "assignment"),
            (1, "process.status", "timeout", "process"),
            (1, "worker.mass", "-1", "oracle"),
            (2, "worker.search.seeks", 3, "matched search"),
            (4, "worker.links.requested", ["pin", 131072], "request"),
            (5, "worker.links.inverse_hits", 1, "lookup"),
            (6, "worker.links.refused", 1, "write accounting"),
            (7, "worker.links.capacity_bytes", 131073, "allocation"),
            (7, "worker.links.replaced", 1, "prediction for replaced"),
            (7, "worker.search.work.read_bytes", 0, "prediction for read_bytes"),
            (7, "worker.search.work.decoded", 1, "decoded positions"),
            (8, "worker.ns", 0, "clock"),
        ):
            with self.subTest(slot=slot, path=path):
                rows = self.rows[:]
                node = rows[slot] = deepcopy(rows[slot])
                *keys, leaf = path.split(".")
                for key in keys:
                    node = node[key]
                node[leaf] = value
                with self.assertRaisesRegex(ValueError, error):
                    p.check_rows(self.base, self.reg, rows, self.expected)

    def test_tiny_lists_bypass_the_table(self):
        tiny = self.expected["role-loop"]
        self.assertEqual(tiny["local"]["capacity_bytes"], 8)
        for a in p.page_models.PAGES:
            prediction = tiny[a]
            self.assertEqual(prediction["decoded"], prediction["positions"])
            self.assertEqual(prediction["capacity_bytes"], 0)
            self.assertNotIn("read_bytes", prediction)
        self.assertIsNone(self.report["role-loop"]["link_hits"]["local/fill"])

    def test_elapsed_and_cpu(self):
        events = self.diagnostics["largest_wall_minus_cpu"]
        self.assertEqual([v["slot"] for v in events[:3]], [2745, 2744, 2746])
        self.assertEqual(events[0]["process_cpu_ns"], 513014000)
        self.assertEqual(events[0]["process_wall_ns"], 5252968250)
        self.assertEqual(len(self.diagnostics["block_4_joint_citations"]), 10)

    def test_citation_dependence(self):
        groups = self.diagnostics["groups"]
        for layout in ("role", "joint"):
            group = groups["ordinary/" + layout]
            self.assertEqual(group["all"]["count_ns"]["ratios"]["local"]["wins"], 10)
            self.assertEqual(len(group["median_losses"]["local"]), 9)
            self.assertLess(group["without_citations"]["count_ns"]["ratios"]["local"]["median"], 1)
            self.assertGreater(min(group["without_one_block"]["local"]), 1)
            self.assertEqual(groups["supplemental/" + layout]["all"]["count_ns"]["ratios"]["FX"]["wins"], 0)
        joint = groups["ordinary/joint"]
        self.assertAlmostEqual(joint["without_block_4"]["count_ns"]["ratios"]["local"]["median"],
                               1.15765, places=5)

    def test_all_individual_losses(self):
        actual = Counter((v["panel"], v["baseline"]) for v in checks.losses(self.measured))
        self.assertEqual(sum(actual.values()), 2587)
        for name, arms in self.diagnostics["products"].items():
            for arm, outcome in arms.items():
                self.assertEqual(actual[name, arm], outcome["losses"])


if __name__ == "__main__":
    unittest.main()
