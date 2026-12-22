"""Small controls for full exposure, readiness and receipt failures."""

import unittest
from fractions import Fraction

from .batch import Limits, Oracle, block_ratio, deterministic, random_phase
from .batch_cases import identical
from .batch_receipts import ROOT, check, replay
from .batch_verify import coefficients, early, inspect, releases


class BatchTest(unittest.TestCase):
    def test_invalid_capacity_cuts_and_empty_queues(self):
        for ready, h in (((), 1), ((1,), 0), ((0,), 1), ((3, 2, 3), 3), ((1, 3), 2)):
            with self.assertRaises(ValueError):
                Limits(ready, h)
        lanes = Limits((1, 3, 3), 3)
        oracle = Oracle(lanes, identical(3, (1, 2), 1, 3))
        for cuts in ((3,), (1, 1, 3), (1, 2), (1, 4), (1, 3, 4)):
            with self.assertRaises(ValueError):
                oracle.cost(cuts)
        with self.assertRaises(ValueError):
            tuple(lanes.phases())

    def test_discounted_infinite_gap_and_forced_singleton(self):
        lanes = Limits((1, 3, 3), 2)
        _, row = inspect(lanes, identical(3, (1, 2), 2, 1, terminal=True), True)
        self.assertEqual(row["optimum"], [(1, 3), (3, 2, False)])
        self.assertEqual(row["single"], (3, 4, False))
        self.assertEqual(row["phases"], [(3, 2, False), (3, 4, False)])

    def test_positive_prefixes_and_negative_readiness(self):
        a, b, mass, ratio = early(2, 64, 2)
        self.assertTrue(a["single"].supported and b["single"].supported)
        self.assertGreater(ratio, 9)
        self.assertTrue(0 < mass < 1)
        self.assertEqual(len(releases(2, 7)), 2)

    def test_separate_limits(self):
        self.assertEqual(deterministic(3, 2), Fraction(9, 5))
        self.assertEqual(random_phase(2, 1), Fraction(7, 6))
        self.assertEqual(random_phase(4, 2), block_ratio(4, 3, 2))
        self.assertEqual(min(coefficients(4, 4, 4)), Fraction(7, 4))

    def test_rejects_mismatched_traces(self):
        for candidate in ((b"x",), (b"x", b"z"), (b"x", b"y", b"z")):
            with self.assertRaises(ValueError):
                list(check((b"x", b"y"), candidate))

    def test_pinned_panel(self):
        report = replay(ROOT, full=False)
        self.assertEqual(
            report["ordered_sha256"],
            "3570d7cf41f65d8014d3487c1b184e96c1f99ffc126df3b3ac0b0f6194b7754d",
        )
        self.assertEqual(
            report["populations"],
            dict(tiny=20560, readiness=264, opponent=669, phase=548, limit=32, early=45),
        )
        self.assertEqual(sum(x["direct"] for x in report["statistics"].values()), 41108)
