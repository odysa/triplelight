"""Keep failed jobs and noisy allocations visible in the paired report."""
import subprocess
import unittest
from unittest import mock

from .packed import ROOT
from .reuse_report import check
from .reuse_run import HEADER, attempt


class ReuseReport(unittest.TestCase):
    def setUp(self):
        self.text = (ROOT / "reuse.tsv").read_text()
        self.lines = self.text.splitlines()

    def test_complete_crossover(self):
        report = check(self.text)
        self.assertEqual(report["attempts"], 192)
        self.assertEqual(report["comparisons"], 144)
        self.assertEqual(report["predictions"]["miss"]["both"]["bytes"], 393312)
        self.assertEqual(report["predictions"]["dense"]["candidate"]["calls"], 0)

    def test_dropped_repeated_and_reordered_attempts_are_errors(self):
        for rows in (self.lines[:-1], self.lines + self.lines[-1:],
                     self.lines[:1] + self.lines[:0:-1]):
            with self.assertRaises(ValueError):
                check("\n".join(rows))

    def change(self, column, value):
        fields = self.lines[2].split("\t")
        fields[HEADER.index(column)] = value
        return "\n".join([*self.lines[:2], "\t".join(fields), *self.lines[3:]])

    def test_zero_or_changed_ledger_and_failed_worker_are_errors(self):
        for field in ("status", "rows", "calls", "requested", "peak", "spill",
                      "materialized", "correct", "clean", "valid", "exit"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                check(self.change(field, "1" if field == "exit" else "0"))

    def test_noise_is_recorded_not_rounded(self):
        mutated = check(self.change("requested", "1000000000"))
        self.assertIn(("forward", "left", "raw", "0", "1", "0"),
                      [item["key"] for item in mutated["mismatches"]])

    @mock.patch("subprocess.run")
    def test_failed_process_is_a_record(self, run):
        run.side_effect = subprocess.TimeoutExpired("worker", 60)
        result = attempt("worker", ("left", "raw", "1", "0", "1"), {})
        self.assertEqual(result[0], "timeout")
        self.assertEqual(result[-1], 124)
        self.assertEqual(len(result), len(HEADER)-6)
