from collections import Counter
import json
from pathlib import Path
import unittest

from factor_fixtures import fixtures, graph
from factor_race import SIZES, UNION, cases, schedule, trace
from factor_race_report import compact, reduce
from factor_union import access, additional, profiles, verify
from factor_union_panel import validate

FOLDER = Path(__file__).resolve().parents[2] / "results/optional-union"


class Union(unittest.TestCase):
    def test_repeated_posting_keeps_independent_choices(self):
        saved = json.loads((FOLDER / "reference.json").read_bytes())["exhaustive"]
        self.assertEqual(verify((0, 0), 3), saved["duplicate"])
        self.assertEqual(verify((0, 1, 0), 2), saved["separated_duplicate"])
        self.assertEqual(sum(case["assignments"] for case in saved.values()), 380160)
        self.assertEqual(saved["duplicate"]["more_than_direct"], 0)

    def test_dense_and_terminal_bounds(self):
        for width in range(2, 16):
            n = 10
            columns = [(2,) * n] * width
            w, d, e = access((1,) * n, columns, 0, False, 0, 0, tuple(range(width)))
            self.assertEqual((w, d), (2 + (1 + 2 * width)*n, 2 + (1 + width)*n))
            self.assertLessEqual(2 * w, 3 * e)
            w, d, e = access((1, 1), [(0, 1)], 0, True, 0, 0, (0,)*width)
            self.assertLessEqual(w, d)
            self.assertLessEqual(2 * w, 3 * e)

    def test_assignment_rotation_and_eligibility(self):
        for scale in SIZES:
            items = list(cases(scale, UNION))
            self.assertEqual(len({f.name for f in items}), 18)
            widths = Counter()
            for item in items:
                shape = profiles(f"SELECT * WHERE {{ {item.body} }}".encode())
                widths["multi" if any(m > 1 for m, _ in shape) else "single" if shape else "other"] += 1
            self.assertEqual(widths, dict(multi=9, single=7, other=2))
            starts = list(schedule(scale, UNION))
            self.assertEqual(len(starts), 576)
            positions, order = Counter(), Counter()
            for i in range(0, len(starts), 2):
                (x, item), (y, other) = starts[i:i+2]
                self.assertEqual(item, other)
                self.assertEqual(y, dict(x, traced=not x["traced"]))
                positions[item.name, x["route"], (i // 2) % 4] += 1
                order[item.name, x["route"], x["traced"]] += 1
            self.assertTrue(all(v == 1 for v in positions.values()))
            self.assertTrue(all(v == 2 for v in order.values()))

    def test_physical_counts_charge_guards_and_aliases(self):
        text = b"".join(graph())
        aligned = next(f for f in additional(1024) if f.name == "aligned")
        plan = dict(intersections=1, exceptions=1, unions=1, sources=2, aliases=0, abandoned=0, races=0,
                    heads_bytes=32, meetings=1024, repeated=1024, corrections=1024)
        valid = validate(aligned, text, (2, 2), plan, 3074, 6147, 5122)
        self.assertEqual(valid["bound"], 5122)
        for d, e, w in [(3073, 6147, 5122), (3074, 6146, 5122), (3074, 6147, 5123)]:
            with self.assertRaises(ValueError):
                validate(aligned, text, (2, 2), plan, d, e, w)
        same = next(f for f in fixtures() if f.name == "repeat")
        plan.update(sources=1, aliases=1, meetings=32, repeated=16, corrections=16)
        validate(same, text, (2, 1), plan, 3074, 195, 99)
        for invalid in [dict(meetings=31), dict(aliases=0), dict(repeated=32), dict(heads_bytes=31)]:
            with self.assertRaises(ValueError):
                validate(same, text, (2, 1), dict(plan, **invalid), 3074, 195, 99)

    def test_trace_and_scope(self):
        row = (b"plan_trace strategy=optional-mass patterns=0 in=1 out=1 us=20 descriptor_bytes=96 "
               b"heads_bytes=32 heads_refused=0 components=1 exceptions=1 seeks=3 counts=2 "
               b"repeated=1 corrections=1 races=0 abandoned=0 intersections=1 meetings=1 last_candidates=0 "
               b"unions=1 sources=1 aliases=1 outcome=accepted\n")
        plan = trace(row, "union")
        self.assertEqual((plan["heads_bytes"], plan["heads_refused"], plan["aliases"]), (32, 0, 1))
        with self.assertRaises(ValueError):
            trace(row, "intersect")
        cohort = json.loads((FOLDER / "reference.json").read_bytes())["scope"]
        self.assertEqual(cohort["assigned"], 94)
        self.assertEqual(sum(cohort["widths"].values()), 94)
        self.assertEqual(cohort["totals"]["single_or_multiple"], 115 + 94 - 2)

    def test_archive_preserves_physical_losses_and_controls(self):
        report = compact(reduce(FOLDER / "trials.jsonl.gz", UNION), UNION)
        self.assertEqual(json.dumps(report, sort_keys=True, indent=2) + "\n", (FOLDER / "report.json").read_text())
        self.assertEqual(report["source"], "bd18d79787550f946c0a81d0e51551a4e8a5ec5374c3558e11fc5dc35db6e144")
        self.assertEqual(report["host"]["worker"]["revision"], "31b671b57574ee4898f886c9a3fcf35efbf18bb7")
        for panel in report["panels"].values():
            self.assertEqual(panel["outcomes"], {"ok": 1152})
            self.assertEqual(len(panel["cases"]), 18)
            self.assertEqual(panel["unions"]["cases"], 9)
            self.assertEqual(panel["unions"]["versus_race"]["probes"]["fewer"], 9)
            self.assertEqual(panel["cases"]["double_spike"]["probes"]["union"], 6)
        large = report["panels"]["16384"]["cases"]
        self.assertEqual(large["binary_overlap"]["initial"]["index_bytes"], [93073, 14086, 14086, 22474])
        self.assertGreater(large["aligned"]["probes"]["union"], large["aligned"]["probes"]["direct"])
