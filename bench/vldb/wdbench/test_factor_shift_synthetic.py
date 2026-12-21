"""Boundary and error retention for the historical CPU diagnostic."""

from pathlib import Path
import unittest

from factor_compressed_receipts import read
from factor_scope import digest
from factor_shift_synthetic import COUNTERS, delta, summary


class Historical(unittest.TestCase):
    def test_thresholds_are_strict_and_signed(self):
        self.assertEqual(delta(10, 9)["over_ten_percent"], 0)
        self.assertEqual(delta(10, 11)["over_ten_percent"], 0)
        self.assertEqual(delta(10, 12)["over_ten_percent"], 1)
        self.assertEqual(delta(10, 5)["over_twice"], 0)
        self.assertEqual(delta(10, 21)["over_twice"], 1)
        self.assertEqual(delta(10, 4)["over_twice"], 1)
        self.assertEqual(delta(10, -1)["negative"], 1)
        self.assertEqual(delta(10, -1)["over_twice"], 0)
        self.assertEqual(delta(0, 3)["zero_observations"], 1)
        self.assertEqual(delta(0, 3)["over_ten_percent"], 0)

    def test_aggregate_reproduction(self):
        root = Path(__file__).resolve().parents[2] / "results"
        file = root / "optional-shift/synthetic.json"
        self.assertEqual(digest(file.read_bytes()), "af4f838c1d0fe1d2dbec303d91ce13c66ab444aaf7468cca33688ceaa879a1cb")
        actual = read(file)
        self.assertEqual(actual, summary(root / "optional-defer/report.json"))
        for name in COUNTERS:
            self.assertEqual(actual["fields"][name]["exact"], 504)
        diagnostic = actual["fields"]["cpu_ns"]
        self.assertEqual(diagnostic["negative"], 2)
        self.assertEqual(diagnostic["over_ten_percent"], 150)
        self.assertEqual(diagnostic["over_twice"], 8)
