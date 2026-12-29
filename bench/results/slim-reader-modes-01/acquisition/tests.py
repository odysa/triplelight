"""Mutation and accounting tests. Only the shipped files are read, no campaign is run."""

from collections import Counter
from hashlib import sha256
from itertools import permutations
import json
import math
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import metrics
import records
import verify


class ReplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        records.check_files()
        cls.study, cls.data = records.read()
        records.check(cls.study, cls.data)
        cls.expected = json.loads((HERE / "receipts/replay.json").read_bytes())
        cls.summary, cls.tsv = verify.reconstruct(cls.study, cls.data, cls.expected["rounding"])

    def change(self, name, offset, field, value):
        row = self.data[name][offset]
        self.assertNotEqual(row[field], value)
        with patch.dict(row, {field: value}), self.assertRaises(ValueError):
            records.check(self.study, self.data)

    def test_manifest(self):
        real = records.digest
        with patch.object(records, "digest", lambda p: "0"*64 if p.name == "calls.tsv.xz" else real(p)):
            with self.assertRaises(ValueError):
                records.check_files()

    def test_coverage(self):
        for name, count in records.LENGTHS.items():
            self.assertEqual(len(self.data[name]), count)
            last = self.data[name].pop()
            try:
                with self.assertRaises(ValueError):
                    records.check(self.study, self.data)
            finally:
                self.data[name].append(last)
        with patch.dict(self.study["sha256"], {"registration": "0"*64}), self.assertRaises(ValueError):
            records.check(self.study, self.data)

    def test_schedule(self):
        letters = set(records.MODES)
        for column in zip(*records.ORDERS, strict=True):
            self.assertEqual(set(column), letters)
        self.assertEqual(Counter(pair for row in records.ORDERS for pair in zip(row, row[1:])),
                         Counter(permutations(letters, 2)))
        for i in range(0, 8, 2):
            self.assertEqual(records.ORDERS[i], records.ORDERS[i+1][::-1])
            self.assertNotEqual(records.LEADS[i], records.LEADS[i+1])
        orders = [[records.MODES[c] for c in seq] for seq in records.ORDERS]
        for a, b in metrics.PAIRS:
            flags = [row.index(a) < row.index(b) for row in orders]
            self.assertEqual(sum(flags), 4)
        self.change("services", 0, "arm", "both")
        self.change("services", 0, "lead", "http")
        self.change("services", 0, "position", 2)
        self.change("services", 1, "submit_ns", self.data["services"][0]["start_ns"])
        self.change("workers", 0, "condition", "reopen")
        self.change("workers", 2, "api", "embedded")

    def test_termination_and_limits(self):
        self.change("services", 0, "rc", 1)
        self.change("services", 0, "low_free_B", 0)
        self.change("services", 0, "abi", 0)
        self.change("workers", 2, "exit", 0)
        self.change("workers", 0, "completed", 1)
        self.change("workers", 0, "peak_rss_bytes", 1)
        self.change("workers", 0, "ready_after_ns", 0)
        self.change("workers", 0, "observed_ns", 0)
        self.change("workers", 0, "stats_files", 1)
        self.change("memory", 2, "oom_kill", 1)
        self.change("memory", 2, "members", 1)
        self.change("memory", 2, "nr_throttled", 1)
        self.change("memory", 2, "swap_B", 4096)
        self.change("memory", 2, "peak_B", 1)

    def test_cache_and_order(self):
        self.change("cache", 1, "offsets_pos", 1)
        self.change("cache", 2, "stock_pos", 1)
        self.change("cache", 4, "step", "post")
        self.change("workers", 1, "previous_end_ns", 0)
        self.change("workers", 0, "open_events", 5)
        self.change("phases", 0, "verified_stream_sha256", "f"*64)
        self.change("phases", 0, "utc_end_ns", 0)
        self.change("phases", 0, "condition", "reopen")

    def test_call_mutations(self):
        for field, value in (("worker", 1), ("sweep", 1), ("ordinal", 1), ("label", 1), ("ok", 0),
                             ("changed", 1), ("verified", 0), ("drop_ns", 123), ("elapsed_ns", 0)):
            self.change("calls", 0, field, value)
        self.change("calls", 36, "exposure", "invalid")
        self.change("calls", 144, "drop_ns", 0)
        self.change("passes", 0, "rows", 0)
        self.change("passes", 0, "verified", 0)
        self.change("passes", 0, "body_B", 0)
        self.change("passes", 0, "elapsed_ns", 0)

    def test_checked_digests(self):
        self.assertEqual(sha256(verify.encode(self.summary)).hexdigest(), self.expected["summary_sha256"])
        self.assertEqual(sha256(self.tsv).hexdigest(), self.expected["pairs_sha256"])
        totals = Counter()
        self.assertEqual(self.tsv.count(b"\n"), 242689)
        observations = self.summary["metrics"]["observations"]
        self.assertEqual(len(observations), 16)
        for result in observations.values():
            self.assertEqual(len(result["contrasts"]), 12)
            for contrast in result["contrasts"].values():
                totals.update({k: contrast[k] for k in ("faster_calls", "slower_calls", "ties")})
        self.assertEqual(totals, Counter(faster_calls=128729, slower_calls=113918, ties=41))
        self.assertEqual([k for k, v in observations.items() if v["screen"]["sham_outside_band"]],
                         ["mini/cold/http/repeat"])
        self.assertEqual([(k, c) for k, v in observations.items() for c in v["screen"]["p99_warnings"]],
                         [("counts/cold/http/repeat", "scalar/offsets"),
                          ("counts/reopen/embedded/repeat", "offsets/stock")])

    def test_serialization_guard(self):
        first = self.expected["rounding"][0]
        cell, comparison, section, key = first["path"]
        branch = {cell: {"contrasts": {comparison: {section: {key: first["portable"]}}}}}
        altered = dict(first, linux=math.nextafter(first["linux"], math.inf))
        with self.assertRaises(ValueError):
            verify.printed_means({"observations": branch}, [altered])
        with self.assertRaises(ValueError):
            verify.printed_means({"observations": branch}, [first, first])
        self.assertEqual(metrics.ranks(range(1, 101)), dict(p50=50, p95=95, p99=99))
        self.assertEqual(metrics.geometric_mean([1.0, 1.0]), 1.0)
        for field, cell in (("elapsed_ns", "01"), ("ready_after_ns", "-1"), ("user_s", "nan"),
                            ("worker_sha256", "abc"), ("ordinal", "-")):
            with self.assertRaises(ValueError):
                records.parse("workers", field, cell)


if __name__ == "__main__":
    unittest.main()
