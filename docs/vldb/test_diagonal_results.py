"""Recompute every generated typed expectation and cross-check subgroup totals on public receipts."""

from collections import Counter
from pathlib import Path
import unittest

from . import diagonal_fixture as disk, diagonal_selection as trial
from audit_pack import parse
from factor_diagnostic import encoded
from factor_scope import digest
from run_queries import canonical

DIRECTORY = Path(__file__).resolve().parents[2] / "bench/results/wd-diagonal"


def load(name):
    return (DIRECTORY / (name + ".json")).read_bytes()


class Diagonal(unittest.TestCase):
    def test_disk(self):
        raw = load("fixture")
        self.assertEqual(digest(raw), "f109578517a0c24072cfa60696662022c4b96d3ae648db984850391e244da390")
        result = parse(raw)
        self.assertEqual(result["source"]["graph"], digest(disk.graph()))
        self.assertEqual(result["worker"]["revision"], trial.WORKER)
        self.assertEqual(result["answers"], {"match": 64})
        self.assertEqual(result["transcript"], digest(encoded(result["attempts"])))
        jobs = trial.order(list(disk.items()), trial.MODES)
        for (_, mode, item), reply in zip(jobs, result["attempts"], strict=True):
            self.assertEqual((item.name, mode), (reply["case"], reply["mode"]))
            self.assertEqual((reply["status"], reply["agreement"], reply["shutdown"]), ("ok", "match", "complete"))
            self.assertEqual(reply["expected"], canonical(item.expected, False))
            if reply["route"] in ("Exhausted", "NoSuccessor"):
                self.assertEqual(reply["expected"][0], 0)
                self.assertTrue(mode.startswith("loop"))
                self.assertLessEqual(reply["work"]["bytes"], reply["peak"])

    def test_original_groups(self):
        raw = load("report")
        self.assertEqual(digest(raw), "5ea25b95cdbb1e8319682af40fd4d6bf7e209ee4d6506919313c67c039ae1c43")
        result = parse(raw)
        schedule = parse(load("schedule"))
        self.assertEqual(result["schedule"], digest(load("schedule")))
        self.assertEqual(result["worker"], parse(load("fixture"))["worker"])
        self.assertEqual(result["reference"]["stages"], dict(historical=3, derived_empty=1, oversized=2))
        total = result["all"]
        self.assertEqual(total["assigned"] * len(trial.MODES), schedule["attempts"])
        for mode, panel in total["modes"].items():
            aggregate = Counter()
            breakdown = {k: Counter() for k in panel["outcomes"]}
            for name, stage in result["stages"].items():
                n = result["reference"]["stages"][name]
                self.assertEqual(stage["assigned"], n)
                current = stage["modes"][mode]
                self.assertEqual(current["assigned"], n)
                aggregate.update(current["totals"])
                for field, values in current["outcomes"].items():
                    self.assertEqual(sum(values.values()), n)
                    breakdown[field].update(values)
                allowed = "count_only" if name == "oversized" else "typed_empty"
                self.assertFalse(set(current["outcomes"]["agreement"]) - {allowed, "unavailable"})
                if mode != "off":
                    self.assertEqual(sum(stage["transitions"][mode].values()), n)
            self.assertEqual(aggregate, panel["totals"])
            self.assertEqual(breakdown, panel["outcomes"])
