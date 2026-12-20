"""Detect changed decisions, probe counters and invalid cut histories without private inputs."""
from copy import deepcopy
import unittest

from .relay_dispatch import read_ledger
from .report import RESULTS, lines
from .spoke_dispatch import MODES, SPLIT_MODES, compare, validate


class PublicSpokes(unittest.TestCase):
    directory = RESULTS / "spokes"

    def test_complete_ledger(self):
        runs = read_ledger(self.directory / "runs.jsonl")
        cases = lines(self.directory / "predictions.jsonl")
        checked = compare(cases, runs)
        self.assertEqual(set(checked), set(MODES))
        self.assertEqual(checked["spokes1"]["optimum"], 361926)
        self.assertEqual(checked["spokes4"]["optimum"], 352586)
        with self.assertRaises(ValueError):
            compare(cases, runs | {"runs": runs["runs"][:-1]})
        for key in ("rows", "citation_miss", "rect_no", "private_data"):
            changed = deepcopy(runs)
            entry = next(r for r in changed["runs"] if r["policy"] == "spokes4")
            entry[key] = entry.get(key, 0)+1
            with self.assertRaises(ValueError):
                compare(cases, changed)

    def test_bound_and_trace_identity(self):
        cases = lines(self.directory / "predictions.jsonl")
        with self.assertRaises(ValueError):
            validate(cases[::-1])
        for key in ("extra_events", "upper", "lower", "intersection_checks"):
            changed = deepcopy(cases)
            state = changed[-1]["predictions"]["spokes1"]["optimum"]["history"][-1]
            state[key] += 1
            with self.assertRaises(ValueError):
                validate(changed)

    def test_separate_axis_and_cross_ledgers(self):
        directory = RESULTS / "spoke-ablations"
        cases = lines(directory / "predictions.jsonl")
        runs = read_ledger(directory / "runs.jsonl")
        checked = compare(cases, runs, ablate=True)
        self.assertEqual(set(checked), set(SPLIT_MODES))
        self.assertEqual(len(runs["runs"]), 70)
        for width, delta in ((1, 212), (4, 225)):
            axis, combined = checked[f"seed-axis{width}"], checked[f"spokes{width}"]
            self.assertEqual(axis["optimum"] - combined["optimum"], delta)
        with self.assertRaises(ValueError):
            compare(cases, runs | {"revision": "0"*40}, ablate=True)
        for mode, key in (("seed-axis4", "rect_no"), ("seed-cross1", "sealed")):
            changed = deepcopy(cases)
            changed[-1]["predictions"][mode]["counts"][key] += 1
            with self.assertRaises(ValueError):
                validate(changed, ablate=True)
        cases[0]["predictions"]["seed-cross1"]["warm_events"] = 1
        with self.assertRaises(ValueError):
            validate(cases, ablate=True)
