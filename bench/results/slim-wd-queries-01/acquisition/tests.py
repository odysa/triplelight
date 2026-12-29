"""Negative tests operate on in-memory copies of the public tables, with no filesystem writes."""

from contextlib import contextmanager
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import metrics
import records
import verify


@contextmanager
def replacement(record, key, new):
    old = record[key]
    record[key] = new
    try:
        yield
    finally:
        record[key] = old


class ReplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        records.check_files()
        cls.study, cls.raw = records.read()

    def test_complete_replay(self):
        verify.audit(self.study, self.raw)

    def test_private_configuration_and_population(self):
        s = self.study
        for row, field, value in (
            (s, "same_boot", False),
            (s["sha256"], "registration", "0" * 64),
            (s["policy"], "optimizer_statistics", True),
            (s["policy"], "spill", False),
            (s["controls"], "cache_mib", 4096),
            (s["subsets"]["mini"], "queries", 482),
            (s["enrollment"]["counts"], "verified", 40319),
        ):
            with self.subTest(field=field), replacement(row, field, value):
                with self.assertRaises(ValueError):
                    records.check(s, self.raw)

    def test_reject_short_or_extra_ledger(self):
        for name, rows in self.raw.items():
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    records.check(self.study, self.raw | {name: rows[:-1]})
                with self.assertRaises(ValueError):
                    records.check(self.study, self.raw | {name: rows + [rows[-1]]})

    def test_structural_failures_even_without_checksums(self):
        for name, index, field, value in (
            ("services", 0, "lead", "http"),
            ("services", 0, "arm", "R"),
            ("services", 1, "submit_ns", 0),
            ("services", 0, "rc", 1),
            ("services", 0, "abi", 2),
            ("memory", 2, "members", 1),
            ("memory", 2, "swap_B", 1),
            ("memory", 2, "oom_kill", 1),
            ("memory", 3, "peak_B", 1),
            ("cache", 1, "stock_pos", 1),
            ("cache", 2, "offsets_pos", 1),
            ("cache", 4, "offsets_pos", 1),
            ("cache", 3, "start_ns", 0),
            ("workers", 1, "previous_end_ns", 0),
            ("workers", 0, "stats_files", 1),
            ("workers", 0, "elapsed_ns", 1),
            ("workers", 0, "close_events", 5),
            ("workers", 2, "exit", 0),
            ("workers", 0, "api", "http"),
            ("workers", 0, "condition", "reopen"),
            ("workers", 0, "peak_rss_bytes", 127),
            ("passes", 0, "rows", 0),
            ("passes", 0, "body_B", 0),
            ("passes", 1, "sweep", "fresh"),
            ("calls", 0, "elapsed_ns", 0),
            ("calls", 0, "changed", 1),
            ("calls", 0, "ok", 0),
            ("calls", 0, "verified", 0),
            ("calls", 1, "label", 0),
            ("calls", 36, "exposure", "unknown"),
            ("calls", 144, "drop_ns", 0),
            ("calls", -1, "sweep", 0),
        ):
            row = self.raw[name][index]
            with self.subTest(table=name, field=field, index=index), replacement(row, field, value):
                with self.assertRaises(ValueError):
                    records.check(self.study, self.raw)

    def test_preserved_sum_cannot_hide_reassignment(self):
        a, b = self.raw["calls"][:2]
        with replacement(a, "elapsed_ns", a["elapsed_ns"] + 1):
            with replacement(b, "elapsed_ns", b["elapsed_ns"] - 1):
                records.check(self.study, self.raw)
                with self.assertRaisesRegex(ValueError, "reduction drift"):
                    verify.audit(self.study, self.raw)

    def test_clean_reduction_math(self):
        self.assertEqual(metrics.ranks([4, 1, 3, 2]), {"p50": 2, "p95": 4, "p99": 4})
        self.assertEqual(metrics.ranks(range(1, 101)), {"p50": 50, "p95": 95, "p99": 99})
        self.assertAlmostEqual(metrics.gm([0.5, 2.0]), 1)
        # Block time sums dominate the estimator, even with no change to the second request.
        cells = {arm: {} for arm in "SO"}
        for block in range(6):
            for arm, ns in (("O", [90, 1]), ("S", [9, 1])):
                cells[arm][block] = [dict(label=i, exposure="none", elapsed_ns=t) for i, t in enumerate(ns)]
        main, checks = metrics.paired(cells, ("counts", "cold", "http", "fresh"), "OS", bytearray())
        self.assertAlmostEqual(main["balanced_time_ratio"], 9.1)
        self.assertEqual(main["ties"], 6)
        self.assertEqual(main["slower_calls"], 6)
        self.assertEqual(main["slower_cases"], 1)
        self.assertEqual(checks["total_delta_by_label_ns"], {0: 486, 1: 0})


if __name__ == "__main__":
    unittest.main(verbosity=2)
