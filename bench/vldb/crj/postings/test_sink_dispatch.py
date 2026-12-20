"""Exercise the privacy boundary and all independently observed counters."""
from copy import deepcopy
import unittest

from .relay_dispatch import read_ledger
from .report import RESULTS, lines
from .sink_dispatch import compare, validate


class PublicSink(unittest.TestCase):
    directory = RESULTS / "sink"

    def test_coverage_and_worker_comparisons(self):
        runs = read_ledger(self.directory / "runs.jsonl")
        cases = lines(self.directory / "predictions.jsonl")
        counts = compare(cases, runs)
        self.assertEqual(len(runs["runs"]), 50)
        self.assertEqual(counts["sink1"]["events"], 561578)
        self.assertEqual(counts["sink4"]["events"], 541232)
        self.assertEqual(counts["sink4"]["sink_max_roles"], 4)
        for key in ("citation_miss", "sink_live", "sink_components", "sink_max_members", "raw_ids"):
            changed = deepcopy(runs)
            row = next(r for r in changed["runs"] if r["policy"] == "sink4")
            row[key] = row.get(key, 0)+1
            with self.assertRaises(ValueError):
                compare(cases, changed)

    def test_reject_impossible_bounds_and_wrong_cohort(self):
        cases = lines(self.directory / "predictions.jsonl")
        with self.assertRaises(ValueError):
            validate(cases[::-1])
        for key in ("probes", "visits", "max_roots", "rounds", "scc_members", "live"):
            changed = deepcopy(cases)
            changed[-1]["predictions"]["sink1"][key] = 10**12
            with self.assertRaises(ValueError):
                validate(changed)

    def test_continuation_matches_both_fresh_baselines(self):
        folder = RESULTS / "solo"
        runs = read_ledger(folder / "runs.jsonl")
        cases = lines(folder / "predictions.jsonl")
        totals = compare(cases, runs, solo=True)
        self.assertEqual(len(runs["runs"]), 70)
        for w, delta in ((1, 340), (4, 56)):
            old, new = totals[f"sink{w}"], totals[f"solo{w}"]
            self.assertEqual(new["events"]-old["events"], delta)
            self.assertLess(new["citation_miss"], old["citation_miss"])
        with self.assertRaises(ValueError):
            compare(cases, runs)
        cases[-1]["predictions"]["solo4"]["visits"] = 0
        with self.assertRaises(ValueError):
            validate(cases, True)
