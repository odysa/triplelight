"""Regression checks for reservations, outcome receipts and the hidden suffixes."""
import unittest

from .packed import ROOT
from .staged import DEMANDS, HEADER, MODES, staged_peak
from .staged_report import capacity_counts, check, extract, order_peak, suffix_choices


class StagedGrowth(unittest.TestCase):
    def test_receipts_check_every_column_and_both_validity_and_order(self):
        data = (ROOT / "staged.tsv").read_text()
        completed = check(data)
        self.assertEqual(len(completed), len(MODES))
        self.assertEqual(len(DEMANDS), 20)
        self.assertEqual(completed["staged_flat_open"]-completed["staged_flat"], {(385, 0)})
        self.assertEqual(completed["staged_flat"]-completed["staged_flat_open"], {(257, 257)})
        lines = data.splitlines()
        log = "\n".join("test ... stage-check "+r for r in lines[1:])
        self.assertEqual(extract(log)+"\n", data)
        for i in range(len(HEADER)+1):
            changed = lines[1].split("\t")
            changed[i] += "1"
            with self.assertRaises(ValueError):
                check("\n".join([lines[0], "\t".join(changed), *lines[2:]]))
        for altered in (lines[:-1], lines+[lines[-1]], [lines[0], lines[2], lines[1], *lines[3:]]):
            with self.assertRaises(ValueError):
                check("\n".join(altered))

    def test_capacity_receipts_preserve_reported_overshoot(self):
        data = (ROOT / "staged-capacities.tsv").read_text()
        header, row = data.splitlines()
        capacity_counts(data)
        self.assertEqual(extract("x stage-capacities "+row, True)+"\n", data)
        self.assertEqual(capacity_counts(header+"\n5290\t5125\t165\t3\t48")["wider_vectors"], 3)
        for bad in ("5290\t5125\t165\t0\t48", "5290\t5124\t166\t1\t48",
                    "5290\t5125\t165\t5126\t1", row+"\n"+row):
            with self.assertRaises(ValueError):
                capacity_counts(header+"\n"+bad)

    def test_staged_witness_and_rounding_can_change_feasibility(self):
        choices = suffix_choices()
        self.assertEqual(choices["old_early"], [358])
        self.assertEqual(choices["old_late"], list(range(257, 280)))
        for n, j in ((256, 257), (257, 358), (257, 359), (257, 514)):
            self.assertEqual(order_peak(n, j, 24, 24, 24), (staged_peak(n, j), 72*j+48*n))
        self.assertLessEqual(staged_peak(257, 358), 30792)
        self.assertGreater(order_peak(257, 358, 24, 24, 24, 16)[0], 30792)
