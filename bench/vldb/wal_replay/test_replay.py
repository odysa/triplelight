"""Boundary tests and one complete in-memory replay, no engines or network."""
from contextlib import redirect_stdout
from copy import deepcopy
import csv
from fractions import Fraction
from io import StringIO
import json
from pathlib import Path
from statistics import median
import tempfile
import unittest
from unittest.mock import patch

if __package__:
    from . import bundle as b, export, readout, replay
    from .frozen import lifecycle_tail as tail
else:
    import bundle as b
    import export
    import readout
    import replay
    from frozen import lifecycle_tail as tail


class Boundaries(unittest.TestCase):
    def test_boot_mapping(self):
        first = "00000000-0000-4000-8000-000000000001"
        other = "00000000-0000-4000-8000-000000000002"
        expected = "931e3f85-13e4-811e-a1ff-aae796164d90"
        self.assertEqual(export.boot_tag(*([first]*4)), expected)
        self.assertNotEqual(export.boot_tag(*([other]*4)), expected)
        with self.assertRaisesRegex(ValueError, "mixed"):
            export.boot_tag(first, first, other, first)

    def test_strict_overlap_and_single_count(self):
        def sample(start, stop, phase="concurrent"):
            return dict(kind="write" if phase == "wal" else "read", phase=phase,
                        status="Completed", start_ns=start, end_ns=stop)

        events = [sample(10, 20, "wal"), sample(25, 30, "wal"),
                  sample(1, 10), sample(11, 27), sample(30, 32)]
        windows = b.receipt.windows(events)
        self.assertEqual(windows["overlap"]["attempts"], 1)
        self.assertEqual(windows["overlap"]["p99_ms"], 16 / 1e6)
        self.assertEqual(windows["concurrent_without_overlap"]["attempts"], 2)
        self.assertEqual(windows["foreground"]["attempts"], 3)

    def test_process_threshold(self):
        for n in (299, 300):
            base = dict(Completed=300, p50_ms=1.0, p99_ms=2.0)
            stage = dict(status="Completed", samples=[], windows=dict(
                baseline=base, overlap={**base, "Completed": n},
                concurrent_without_overlap=dict(attempts=0)))
            trial = dict(index=0, label="A", stages=dict(wal=stage))
            self.assertEqual(tail.process(trial, "wal", 300, 1)["enough_reads"], n == 300)

    def test_corrupt_package_withholds_output(self):
        output = StringIO()
        with patch.dict(b.PUBLIC, manifest="0"*64), redirect_stdout(output):
            self.assertEqual(replay.main([]), 2)
        self.assertNotIn("runs", json.loads(output.getvalue()))


class Replay(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.summary, cls.endpoints, cls.reductions = replay.replay(list(b.INDEX))
        cls.pilot, cls.linked = cls.summary["runs"]

    def test_denominators(self):
        self.assertEqual(self.summary["status"], 1)
        self.assertEqual(b.digest(self.endpoints), b.ENDPOINTS)
        for row, total in ((self.pilot, 31518), (self.linked, 35198)):
            seen = row["outcomes"]
            for level, size in (("trials", 8), ("stages", 32), ("all_calls", total)):
                self.assertEqual(seen[level], dict(attempts=size, Completed=size, Error=0,
                                                    Timeout=0, OOM=0, Wrong=0))
            self.assertEqual(row["late_completed_reads"], 0)
            self.assertEqual(seen["not_started"], 0)

    def test_pilot_remains_ineligible(self):
        self.assertEqual(self.pilot["status"], 1)
        self.assertTrue(self.pilot["qualified"])
        self.assertIsNone(self.pilot["historical_normalized"])
        self.assertIsNone(self.pilot["p99"])
        self.assertIsNone(self.pilot["operating_points"])
        self.assertEqual(self.pilot["outcomes"]["overlaps"]["compact"], [45, 62, 62, 44, 45, 62, 61, 45])
        coverage, gate = self.reductions["pilot"]
        with self.assertRaises(ValueError):
            readout.comparisons(coverage, {**gate, "eligible": True})

    def test_paired_order_and_exceptions(self):
        self.assertEqual(self.linked["status"], 0)
        for name, wins in (("wal", 4), ("compact", 3)):
            rows = [r for r in self.linked["p99"]["pairs"] if r["stage"] == name]
            self.assertEqual([(r["A_index"], r["B_index"]) for r in rows],
                             [(0, 1), (3, 2), (4, 5), (7, 6)])
            self.assertEqual(sum(r["absolute_B_minus_A_ms"] < 0 for r in rows), wins)
            self.assertEqual(sum(r["normalized_B_over_A"] > 1 for r in rows), wins)
        self.assertAlmostEqual(rows[1]["absolute_B_minus_A_ms"], 0.004708)

    def test_independent_block_ratios_from_integer_nanoseconds(self):
        results = self.linked["p99"]["summary"]
        for name, actual in results.items():
            trials = [r for r in self.reductions["links16"][0]["processes"] if r["stage"] == name]
            for mode in ("absolute", "normalized"):
                values = [Fraction(round(r["overlap_p99_ms"] * 1e6),
                                   1 if mode == "absolute" else round(r["baseline_p99_ms"] * 1e6))
                          for r in trials]
                blocks = [(values[i+1] + values[i+2]) / (values[i] + values[i+3]) for i in (0, 4)]
                self.assertAlmostEqual(actual[mode + "_median_block_B_over_A"],
                                       float(median(blocks)), places=13)

    def test_wrong_pairing_rejected(self):
        coverage, gate = deepcopy(self.reductions["links16"])
        coverage["processes"][0]["label"] = "B"
        with self.assertRaisesRegex(ValueError, "pairing"):
            readout.comparisons(coverage, gate)

    def test_exported_tables(self):
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp) / "report"
            replay.save(out, self.summary, self.endpoints, self.reductions)
            self.assertEqual((out / "endpoints.json").read_bytes(), self.endpoints)
            self.assertFalse((out / "pilot" / "p99_pairs.csv").exists())
            with (out / "links16" / "p99_pairs.csv").open(encoding="utf-8", newline="") as stream:
                self.assertEqual(len(list(csv.DictReader(stream))), 8)
            with (out / "pilot" / "active_processes.csv").open(encoding="utf-8", newline="") as stream:
                rows = list(csv.DictReader(stream))
                self.assertEqual(len(rows), 16)
                self.assertNotIn("overlap_p99_ms", rows[0])
            with self.assertRaises(FileExistsError):
                replay.save(out, self.summary, self.endpoints, self.reductions)


if __name__ == "__main__":
    unittest.main()
