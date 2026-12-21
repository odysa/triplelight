from collections import Counter
import json
from pathlib import Path
import unittest

from factor_follow import additional, alternating, base, check_joined, check_single, single
from factor_follow_panel import coupled
from factor_race import FOLLOW, SIZES, cases, schedule, source_graph, trace
from factor_race_report import compact, reduce
from factor_scope import digest
from test_factor_panel import explicit

FOLDER = Path(__file__).resolve().parents[2] / "results/optional-follow"


class Follow(unittest.TestCase):
    def test_models_include_losses_and_credit_guards(self):
        published = json.loads((FOLDER / "reference.json").read_bytes())
        self.assertEqual(sum(v["assignments"] for v in published.values()), 534004)
        self.assertEqual(check_single(4, (0,)), published["single"])
        self.assertEqual(check_single(3, (0, 0)), published["alias"])
        self.assertEqual(check_joined(2, 2), published["joined_two"])
        for stats in published.values():
            self.assertEqual(stats["assignments"], sum(stats[k] for k in ("fewer", "equal", "more")))
            self.assertGreater(stats["more"], 0)
            self.assertGreater(stats["fewer"], 0)

    def test_terminal_and_unfunded_dense_posting(self):
        a, w, d, miss, hits = single((1, 1, 1, 1), [(1, 1, 1, 0)], 0, False, 0, 0, (0,))
        self.assertEqual((a, w, d, miss, hits), (12, 12, 10, 0, 0))
        a, w, _, miss, hits = single((1, 0, 1, 1, 1, 0), [(0, 1, 1, 1, 0, 2)], 0, True, 0, 0, (0,))
        self.assertEqual((a + 1, miss, hits), (w, 1, 2))

    def test_alternating_and_dense_exact_costs(self):
        size = 50
        live = (1,) * size
        gaps = (1, 0) * (size // 2)
        for n in range(2, 16):
            for q in range(1, 17-n):
                a, w, d, miss, hits = base(n, live, [live] * q, False)
                self.assertEqual((a, miss, hits), (d+q, 0, q*(size-1)))
                a, w, d, miss, hits = base(n, live, [gaps] * q, False)
                self.assertEqual((a-w, miss, hits), (q*size//2, q*size//2, 0))

    def test_trace_retains_charge_for_failed_read(self):
        row = (b"plan_trace strategy=optional-mass patterns=0 in=1 out=1 us=20 descriptor_bytes=96 "
               b"heads_bytes=16 heads_refused=0 components=1 exceptions=1 seeks=3 counts=5 "
               b"repeated=1 corrections=1 races=0 abandoned=0 intersections=1 meetings=2 last_candidates=0 "
               b"unions=1 sources=1 aliases=0 joined=1 live=2 base_probes=6 "
               b"credits=0 point_reads=2 point_hits=1 outcome=accepted\n")
        plan = trace(row, "follow")
        ordered = {k: v for k, v in plan.items() if k not in ("credits", "point_reads", "point_hits")}
        ordered.update(seeks=4, counts=4)
        self.assertEqual(coupled(ordered, plan), (1, 1))
        for bad in [dict(counts=4), dict(seeks=4), dict(meetings=1), dict(point_hits=3), dict(point_reads=1)]:
            with self.assertRaises(ValueError):
                coupled(ordered, dict(plan, **bad))
        with self.assertRaises(ValueError):
            trace(row, "joined")

    def test_new_mapping_bags_and_preserved_rotation(self):
        facts = [line.split()[:3] for line in alternating(1024)]
        for item in additional(1024):
            self.assertEqual(explicit(facts, item.body), item.count, item.name)
        for size in SIZES:
            self.assertEqual(len(list(cases(size, FOLLOW))), 30)
            trials = list(schedule(size, FOLLOW))
            self.assertEqual(len(trials), 960)
            positions, first = Counter(), Counter()
            for i in range(0, len(trials), 2):
                (x, a), (y, b) = trials[i:i+2]
                self.assertEqual(a, b)
                self.assertEqual(y, dict(x, traced=not x["traced"]))
                positions[a.name, x["route"], (i // 2) % 4] += 1
                first[a.name, x["route"], x["traced"]] += 1
            self.assertTrue(all(v == 1 for v in positions.values()))
            self.assertTrue(all(v == 2 for v in first.values()))
            text = b"".join(source_graph(size, FOLLOW))
            self.assertTrue(text.endswith(b"".join(alternating(size))))
            expected = {
                1024: "1a746e33f69c9f1a20c8acce6098a3c886c8201578e4d801dfdd34328c432e30",
                16384: "6726e046555b9c7e00f6c68730272ab50b877d1677220cd491a26214fa2bc494",
            }
            self.assertEqual(digest(text), expected[size])

    def test_preserved_capture(self):
        report = compact(reduce(FOLDER / "trials.jsonl.gz", FOLLOW), FOLLOW)
        self.assertEqual(json.dumps(report, sort_keys=True, indent=2) + "\n", (FOLDER / "report.json").read_text())
        self.assertEqual(report["source"], "66de9db0876d98104e46b8dd65fc2f4506c92f6182eee3f7e3e7a2f87d19f28a")
        self.assertEqual(report["host"]["worker"]["revision"], "b5abbe41f6eb871dcf5391640e591e7d81d79e49")
        for panel in report["panels"].values():
            self.assertEqual(panel["outcomes"], {"ok": 1920})
            self.assertEqual(len(panel["cases"]), 30)
            self.assertEqual(panel["follow"]["cases"], 28)
            for case in panel["cases"].values():
                totals = case["probes"]
                self.assertLessEqual(totals["follow"], case["bound"])
                self.assertEqual(totals["follow"] + case["point_hits"], totals["joined"] + case["point_misses"])
            alternating_case = panel["cases"]["alternating_join"]
            self.assertGreater(alternating_case["probes"]["follow"], alternating_case["probes"]["joined"])
            dense_case = panel["cases"]["joined_aligned"]
            self.assertLess(dense_case["probes"]["follow"], dense_case["probes"]["joined"])
            self.assertGreater(dense_case["probes"]["follow"], dense_case["probes"]["direct"])
