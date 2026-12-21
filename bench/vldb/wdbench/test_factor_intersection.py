from collections import Counter
from copy import deepcopy
import json
from pathlib import Path
import unittest

from factor_fixtures import fixtures, graph
from factor_intersection import check_meetings, components, exhaustive, forced, leap
from factor_race import INTERSECTION, SIZES, schedule, trace
from factor_race_report import compact, cost_check, paired, reduce

FOLDER = Path(__file__).resolve().parents[2] / "results/optional-intersection"


class Intersection(unittest.TestCase):
    def test_degree_vectors(self):
        reference = json.loads((FOLDER / "reference.json").read_bytes())
        self.assertEqual(exhaustive(), reference["exhaustive"])
        self.assertEqual(reference["exhaustive"]["assignments"], 62856)
        self.assertEqual(reference["exhaustive"]["violations_without_final_rule"], 860)

    def test_tight_and_final(self):
        tight = (1, 1, 1, 1), (1, 1, 1, 0), 0, False, 0
        self.assertEqual(forced(*tight), (10, 8))
        self.assertEqual(leap(*tight), (4, 12))
        final = (1, 1), (0, 1), 0, True, 0
        self.assertEqual(forced(*final), (5, 3))
        self.assertEqual(leap(*final), (2, 4))
        self.assertEqual(leap(*final, repair=False), (2, 5))

    def test_balanced_eligibility_and_independent_meetings(self):
        for size in SIZES:
            trials = list(schedule(size, INTERSECTION))
            modes, positions = Counter(), Counter()
            for j in range(0, len(trials), 2):
                (x, item), (y, other) = trials[j:j+2]
                self.assertEqual(item, other)
                self.assertEqual(dict(x, traced=not x["traced"]), y)
                modes[item.name, x["route"], x["traced"]] += 1
                positions[item.name, x["route"], (j // 2) % 4] += 1
            self.assertEqual(len(trials), 384)
            self.assertTrue(all(n == 2 for n in modes.values()))
            self.assertTrue(all(n == 1 for n in positions.values()))
        data = b"".join(graph())
        cases = {f.name: f"SELECT * WHERE {{ {f.body} }}".encode() for f in fixtures()}
        self.assertEqual(sum(components(q) for q in cases.values()), 7)
        for name, n, r in [("sparse", 32, 16), ("binary_base", 32, 16), ("inverse", 16, 8),
                           ("outside", 0, 0), ("dense", 1024, 1024), ("spike", 1, 1), ("optional_product", 32, 16)]:
            row = dict(meetings=n, repeated=r, corrections=r)
            check_meetings(cases[name], data, row)
            with self.assertRaises(ValueError):
                check_meetings(cases[name], data, dict(row, meetings=n+1))
        self.assertEqual(components(b"SELECT * WHERE { ?x1 <urn:a> ?x2 OPTIONAL { ?x1 <urn:b> ?x2 } }"), None)

    def test_refuse_mislabeled_controls_and_weak_bound(self):
        direct = dict(counts=1025, seeks=1025)
        extra = dict(counts=3, seeks=2)
        race = dict(counts=5, seeks=4, abandoned=4, exceptions=1, races=1)
        active = dict(counts=3, seeks=4, abandoned=0, exceptions=1, races=0,
                      meetings=1, intersections=1, last_candidates=0)
        plans = dict(direct=direct, exceptions=extra, race=race, intersect=active)
        spike = next(f for f in fixtures() if f.name == "spike")
        result = cost_check(spike, plans, INTERSECTION)
        self.assertEqual(result["bound"], 7)
        for fields in [dict(seeks=5), dict(races=1), dict(intersections=0), dict(last_candidates=1)]:
            altered = deepcopy(plans)
            altered["intersect"].update(fields)
            with self.assertRaises(ValueError):
                cost_check(spike, altered, INTERSECTION)
        joined = next(f for f in fixtures() if f.name == "joined_base")
        with self.assertRaises(ValueError):
            cost_check(joined, plans, INTERSECTION)

    def test_archive_includes_both_scales_and_fallbacks(self):
        report = compact(reduce(FOLDER / "trials.jsonl.gz", INTERSECTION), INTERSECTION)
        self.assertEqual(json.dumps(report, sort_keys=True, indent=2) + "\n", (FOLDER / "report.json").read_text())
        self.assertEqual(report["source"], "a51de083b0aa489f103c7ceb7d260d0412d75e79b127934430a0e1315d3da57e")
        self.assertEqual(report["host"]["worker"]["revision"], "f4dea12c170522b0ab0c9870a6a99dbe8f9ffd79")
        for panel in report["panels"].values():
            self.assertEqual(panel["outcomes"], {"ok": 768})
            self.assertEqual(len(panel["cases"]), 12)
            self.assertEqual(panel["intersections"]["cases"], 7)
            self.assertEqual(panel["intersections"]["versus_race"]["probes"]["fewer"], 7)
            self.assertEqual(panel["cases"]["outside"]["probes"]["intersect"], 4)

    def test_extended_trace_and_ties(self):
        row = (b"plan_trace strategy=optional-mass patterns=0 in=1 out=1 us=15 descriptor_bytes=64 "
               b"components=1 exceptions=1 seeks=4 counts=3 repeated=1 corrections=1 races=0 "
               b"abandoned=0 intersections=1 meetings=1 last_candidates=0 outcome=accepted\n")
        self.assertEqual(trace(row, "intersect")["intersections"], 1)
        with self.assertRaises(ValueError):
            trace(row, "race")
        stats = paired([dict(race=2, intersect=1), dict(race=0, intersect=0), dict(race=1, intersect=2)])
        self.assertEqual(stats, dict(fewer=1, equal=1, more=1, positive_denominators=2, median_ratio=0.5, max_ratio=2))
