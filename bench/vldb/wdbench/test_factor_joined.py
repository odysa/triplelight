from collections import Counter
import json
from pathlib import Path
import unittest

from factor_fixtures import graph
from factor_joined import access, additional, joined, verify
from factor_race import JOINED, SIZES, cases, schedule, trace
from factor_race_report import compact, reduce
from test_factor_panel import explicit
from factor_union_panel import validate

FOLDER = Path(__file__).resolve().parents[2] / "results/optional-joined"


class Joined(unittest.TestCase):
    def test_reference_models_and_static_partition(self):
        saved = json.loads((FOLDER / "reference.json").read_bytes())
        self.assertEqual(sum(mode["assignments"] for mode in saved["exhaustive"].values()), 355184)
        for name, slots, size in [("guards", (), 3), ("one", (0,), 3), ("two", (0, 1), 2), ("duplicate", (0, 0), 3)]:
            self.assertEqual(verify(slots, size), saved["exhaustive"][name])
        stats = saved["scope"]["totals"]
        self.assertEqual(stats["combined"], saved["scope"]["assigned"] + stats["single_mandatory"])
        self.assertEqual(stats["eligible"], stats["combined"] + stats["mandatory_only"] + stats["only_guards"])
        self.assertEqual(stats["prior_select_failures"], 20)
        self.assertEqual(stats["combined"], 291)

    def test_dense_family_tight_limit_and_nonmatching_join(self):
        d = 11
        for n in range(2, 16):
            for m in range(1, 17 - n):
                base = [(1,) * d] * n
                columns = [(2,) * d] * m
                w, direct, lower = access(base, [0] * n, columns, tuple(range(m)), 0, True, 0)
                self.assertEqual((w, direct), (n + (n + 2*m) * d, n + (n+m) * d))
                self.assertLessEqual(w, lower)
        self.assertEqual(access([(1, 0), (0, 2)], [0, 1], [(2, 2)], (0,), 1, False, 0), (5, 5, 5))
        self.assertEqual(access([(0, 0), (0, 2)], [0, 1], [(2, 2)], (0,), 1, False, 0), (2, 2, 2))

    def test_scope_and_rotation(self):
        for size in SIZES:
            items = list(cases(size, JOINED))
            self.assertEqual(len({f.name for f in items}), 24)
            matches = Counter()
            for item in items:
                for _, m, _ in joined(f"SELECT * WHERE {{ {item.body} }}".encode()):
                    matches["active" if m else "guards"] += 1
            self.assertEqual(matches, dict(active=6, guards=1))
            starts = list(schedule(size, JOINED))
            self.assertEqual(len(starts), 768)
            order, first = Counter(), Counter()
            for i in range(0, len(starts), 2):
                (x, item), (y, other) = starts[i:i+2]
                self.assertEqual(item, other)
                self.assertEqual(dict(x, traced=not x["traced"]), y)
                order[item.name, x["route"], (i // 2) % 4] += 1
                first[item.name, x["route"], x["traced"]] += 1
            self.assertTrue(all(v == 1 for v in order.values()))
            self.assertTrue(all(v == 2 for v in first.values()))

    def test_dense_join_exact_counts_and_failed_charges(self):
        data = b"".join(graph())
        aligned = next(f for f in additional(1024) if f.name == "joined_aligned")
        plan = dict(intersections=1, exceptions=1, unions=1, sources=2, aliases=0, abandoned=0, races=0,
                    heads_bytes=32, meetings=1008, repeated=1008, corrections=1008, joined=1, live=1008,
                    base_probes=2019, counts=3026, seeks=3025)
        valid = validate(aligned, data, (2, 2, 2), plan, 4035, 9173, 6051)
        self.assertEqual((valid["minimum"], valid["bound"]), (6051, 6051))
        for bad in [dict(seeks=3024), dict(counts=3025, seeks=3026), dict(joined=0),
                    dict(live=1007), dict(base_probes=2018), dict(meetings=1007)]:
            with self.assertRaises(ValueError):
                validate(aligned, data, (2, 2, 2), dict(plan, **bad), 4035, 9173, 6051)
        for direct, extra, work in [(4034, 9173, 6051), (4035, 9172, 6051), (4035, 9173, 6050)]:
            with self.assertRaises(ValueError):
                validate(aligned, data, (2, 2, 2), plan, direct, extra, work)

    def test_trace_preserves_all_probes(self):
        row = (b"plan_trace strategy=optional-mass patterns=0 in=1 out=1 us=20 descriptor_bytes=96 "
               b"heads_bytes=16 heads_refused=0 components=1 exceptions=1 seeks=3 counts=4 "
               b"repeated=1 corrections=1 races=0 abandoned=0 intersections=1 meetings=1 last_candidates=0 "
               b"unions=1 sources=1 aliases=0 joined=1 live=1 base_probes=5 outcome=accepted\n")
        plan = trace(row, "joined")
        self.assertEqual((plan["base_probes"], plan["seeks"], plan["counts"]), (5, 3, 4))
        with self.assertRaises(ValueError):
            trace(row, "union")

    def test_enumerated_bags(self):
        facts = [line.split()[:3] for line in graph()]
        for item in additional(1024):
            self.assertEqual(explicit(facts, item.body), item.count, item.name)

    def test_preserved_capture(self):
        report = compact(reduce(FOLDER / "trials.jsonl.gz", JOINED), JOINED)
        self.assertEqual(json.dumps(report, sort_keys=True, indent=2) + "\n", (FOLDER / "report.json").read_text())
        self.assertEqual(report["source"], "c74653c2adbd52484a5d5813f59560ae049a06960b426414b46d70c828e859ee")
        self.assertEqual(report["host"]["worker"]["revision"], "9e751d7edd3b94842631a9883f112c8fd2cf88f4")
        for panel in report["panels"].values():
            self.assertEqual(panel["outcomes"], {"ok": 1536})
            self.assertEqual(len(panel["cases"]), 24)
            self.assertEqual(panel["joins"]["cases"], 6)
            self.assertEqual(panel["joins"]["versus_race"]["probes"]["fewer"], 6)
            for case in panel["cases"].values():
                if case["active"]:
                    self.assertLessEqual(case["minimum"], case["probes"]["joined"])
                    self.assertLessEqual(case["probes"]["joined"], case["bound"])
        dense = report["panels"]["16384"]["cases"]["joined_aligned"]
        self.assertEqual(dense["minimum"], dense["bound"])
        self.assertGreater(dense["probes"]["joined"], dense["probes"]["direct"])
