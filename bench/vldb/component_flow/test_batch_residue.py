"""Exact curves and scan boundary cases for a causal random endpoint residue."""

from fractions import Fraction
import unittest

from .batch import Limits
from .batch_residue_receipts import ROOT, run
from .batch_residue import cuts, extra, optimum
from .batch_residue_cases import hidden
from .batch_residue_checks import Intervals, check, curves, profiles


class Residue(unittest.TestCase):
    def test_one_width(self):
        profile = Limits((1, 3, 3), 1)
        self.assertEqual(tuple(cuts(profile, 0)), (1, 2, 3))
        self.assertEqual(optimum(1, 5), (1, (1,)))
        for residue in (-1, 1, True):
            with self.assertRaises(ValueError):
                tuple(cuts(profile, residue))

    def test_local_dispatch_only(self):
        class SeenCuts:
            n, width = 7, 4

            def last(self, i):
                return {0: 2, 1: 5, 3: 4, 4: 7}[i]

        self.assertEqual(tuple(cuts(SeenCuts(), 3)), (1, 3, 4, 7))

    def test_geometry(self):
        count = 0
        for h in range(1, 5):
            for _, profile in profiles(4, h):
                summary = check(profile)
                count += summary[2]
                self.assertLessEqual(summary[3], summary[2])
        self.assertGreater(count, 0)

    def test_clipping_counterexample(self):
        profile = Intervals(3, (2, 4, 3, 4))
        self.assertGreater(check(profile)[4], 0)
        result = hidden(3, 1, 3, 1, 8, False, short=True)
        self.assertEqual(sum(a.fixed for a in result["clipped"]), 56)
        self.assertEqual(sum(a.fixed for a in result["residue"]), 48)

    def test_rare_tail(self):
        for terminal in (True, False):
            for t in (0, 1, 2, 10):
                result = hidden(6, t, 2, 3, 4, terminal)
                self.assertEqual(sum(a.fixed for a in result["residue"]), 12 * 11)
                self.assertEqual(sum(a.primary for a in result["residue"]), 6 * result["best"].primary)

    def test_ordered_archive(self):
        report = run("verify", ROOT)
        self.assertEqual(
            report["ordered_sha256"], "50732607dbdf28505e007fc321aee6da2f4053f4e3c219d8a6612d0f560eefa1"
        )
        self.assertEqual(report["geometry"]["supports"], 1650540)
        self.assertEqual(report["geometry"]["clipped_excess"], 11043)
        self.assertEqual(sum(row["direct"] for row in report["scans"].values()), 79457)

    def test_derivative(self):
        self.assertEqual(extra(2, 2), Fraction(1, 2))
        self.assertEqual(optimum(16, 1), (Fraction(203, 128), (7,)))
        self.assertEqual(optimum(2, 1)[0], Fraction(7, 6))
        self.assertEqual(optimum(3, 0), (1, (1, 2, 3)))
        for h in range(1, 12):
            self.assertEqual(len(list(curves(h))), 6)


if __name__ == "__main__":
    unittest.main()
