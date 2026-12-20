"""Require agreement of every cycle worker arm with the independent simulation."""
from copy import deepcopy
import unittest

from .cycle_dispatch import compare
from .relay_dispatch import read_ledger
from .report import RESULTS, lines


class CycleLedger(unittest.TestCase):
    def test_forecast_and_worker_counters(self):
        folder = RESULTS / "signs"
        forecasts = lines(folder / "predictions.jsonl")
        ledger = read_ledger(folder / "runs.jsonl")
        totals = compare(forecasts, ledger)
        self.assertEqual(len(ledger["runs"]), 170)
        self.assertEqual(totals["cycle-both4"]["events"], 541256)
        self.assertEqual(totals["cycle-descent4"]["descent_no"], 3)
        self.assertEqual(totals["cycle-both4"]["descent_no"], 1)
        self.assertEqual(totals["cycle-priced4"]["items"], 104907)
        for k in ("sink_roles", "anchors", "unions", "transfer_no", "descent_groups", "raw_terms"):
            bad = deepcopy(ledger)
            row = next(r for r in bad["runs"] if r["policy"] == "cycle-reserve4")
            row[k] = row.get(k, 0) + 1
            with self.subTest(counter=k), self.assertRaises(ValueError):
                compare(forecasts, bad)

    def test_reserve_rejects_unsupported_streaks(self):
        folder = RESULTS / "signs"
        records = lines(folder / "predictions.jsonl")
        ledger = read_ledger(folder / "runs.jsonl")
        row = max(records, key=lambda r: r["predictions"]["cycle-reserve4"]["anchors"])
        row["predictions"]["cycle-reserve4"]["max_streak"] = 4
        with self.assertRaisesRegex(ValueError, "progress"):
            compare(records, ledger)
