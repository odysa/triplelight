from collections import Counter
from copy import deepcopy
import json
import os
from pathlib import Path
import sys
import time
import unittest

from factor_fixtures import fixtures, graph
from factor_meter import Meter
from factor_race import ROUTES, SIZES, difference, schedule, trace
from factor_race_report import compact, contrast, cost_check, predictions, reduce, width


class Race(unittest.TestCase):
    def test_balanced_pairs_and_scales(self):
        for size in SIZES:
            data = list(graph(size))
            self.assertEqual(len(set(data)), 10 * size + 96)
            self.assertEqual(len(data), len(set(data)))
            trials = list(schedule(size))
            self.assertEqual(len(trials), 384)
            modes, orders = Counter(), Counter()
            for i in range(0, len(trials), 2):
                (first, item), (second, repeated) = trials[i:i + 2]
                self.assertEqual(item, repeated)
                self.assertEqual(second, dict(first, traced=not first["traced"]))
                modes[item.name, first["route"], first["traced"]] += 1
                orders[item.name, first["route"], (i // 2) % 4] += 1
            self.assertEqual(len(modes), 2 * len(ROUTES) * 12)
            self.assertTrue(all(n == 2 for n in modes.values()))
            self.assertTrue(all(n == 1 for n in orders.values()))

    def test_terminal_probe_and_abandoned_prefix(self):
        direct = dict(counts=1025, seeks=1025)
        extra = dict(counts=3, seeks=2)
        race = dict(counts=5, seeks=4, abandoned=4, exceptions=1, races=1)
        plans = dict(direct=direct, exceptions=extra, race=race, auto=direct)
        spike = next(f for f in fixtures() if f.name == "spike")
        verified = cost_check(spike, plans)
        self.assertEqual(verified["bound"], 13)
        self.assertEqual(verified["winner"], "exceptions")
        for bad in [dict(abandoned=3), dict(counts=15, abandoned=14), dict(exceptions=0)]:
            invalid = deepcopy(plans)
            invalid["race"].update(bad)
            with self.assertRaises(ValueError):
                cost_check(spike, invalid)

    def test_independent_setup_and_metric_ties(self):
        widths = {item.name: width(item) for item in fixtures()}
        self.assertEqual(widths["product"], 0)
        self.assertEqual(widths["optional_product"], 2)
        self.assertEqual(widths["joined_base"], 3)
        logical = [dict(probes=dict(direct=d, exceptions=5), bound=13) for d in (5, 8, 8, 8, 8)]
        rows = [dict(direct=d, exceptions=e, race=r)
                for d, e, r in [(1, 1, 2), (3, 2, 6), (2, 3, 5), (2, 2, 3), (0, 5, 8)]]
        self.assertEqual(predictions(logical, rows), dict(logical_ties=1, measured_ties=1, agree=1,
                                                         disagree=2, above_logical_ratio=1))

    def test_archived_capture_includes_all_assignments(self):
        folder = Path(__file__).resolve().parents[2] / "results/optional-race"
        report = compact(reduce(folder / "trials.jsonl.gz"))
        expected = json.dumps(report, sort_keys=True, indent=2) + "\n"
        self.assertEqual(expected, (folder / "report.json").read_text())
        self.assertEqual(report["source"], "5233821bb87345fbb7a844739ae690bed5ef9a1a96bead4706f29760766204c8")
        self.assertEqual(report["host"]["worker"]["revision"], "802999d9c548bf3b485cf31f8c5e191a57bedcf1")
        for panel in report["panels"].values():
            self.assertEqual(panel["outcomes"], {"ok": 768})
            self.assertEqual(panel["processes"], 384)
            self.assertEqual(len(panel["cases"]), 12)
            self.assertEqual(panel["cases"]["spike"]["probes"]["race"], 9)
            self.assertEqual(panel["summary"]["repeat"]["traced_index_bytes"]["zero_both"], 12)

    def test_trace_and_counter_checks(self):
        row = (b"plan_trace strategy=optional-mass patterns=0 in=1 out=1 us=15 descriptor_bytes=64 "
               b"components=1 exceptions=1 seeks=4 counts=5 repeated=1 corrections=1 races=1 "
               b"abandoned=4 outcome=accepted\n")
        self.assertEqual(trace(row, "race")["abandoned"], 4)
        with self.assertRaises(ValueError):
            trace(row, "direct")
        with self.assertRaises(ValueError):
            difference((1, 1, 9), (2, 2, 8))

    def test_no_ratio_on_zero_denominators(self):
        rows = [dict(direct=x, exceptions=y, race=z) for x, y, z in [(0, 2, 0), (3, 0, 4), (2, 4, 3)]]
        self.assertEqual(contrast(rows), dict(positive_denominators=1, zero_both=1, zero_to_positive=1,
                                              median_ratio=1.5, max_ratio=1.5))

    @unittest.skipUnless(sys.platform == "darwin", "Darwin process counters")
    def test_mach_tick_conversion(self):
        meter = Meter()
        before = meter.observe(os.getpid())
        cpu = time.process_time_ns()
        sum(n * n for n in range(200000))
        used = time.process_time_ns() - cpu
        after = meter.observe(os.getpid())
        interval = difference(before, after)
        self.assertGreater(interval["cpu_ns"], used // 2)
        self.assertLess(interval["cpu_ns"], 2 * used + 1_000_000)
