"""Synthetic positive, malformed and refused HDT transcripts for branch products."""

import unittest

from . import branch_cases as examples, branch_scan, independent as check, selection
from factor_diagnostic import encoded


class TestBranches(unittest.TestCase):
    def setUp(self):
        _, items = examples.payload()
        self.item = e = items["four_masks"]
        self.refs = {e.request.key: e.reference()}
        self.tails = {e.request.key: e.tails}
        self.header = "G fixture 30 10 5 13 4"
        self.meter = "5 40 0 0 0 0 0 0"
        self.work = "1:10,1:9,1:7,1:8,1:6"
        self.complete = f"R 0 complete 67 6,5 1,1,2,2 1,2,4,3 {self.work} {self.meter}"

    def parse(self, line):
        data = f"{self.header}\n{line}\nE 1\n".encode()
        return check.decode(data, [self.item.request], self.refs, self.tails)[self.item.request.key]

    def test_masks_and_missing_mappings(self):
        _, items = examples.payload()
        a = items["four_masks"]
        self.assertEqual(a.tails, (6, 5))
        self.assertEqual(a.projected, [1, 1, 2, 2])
        self.assertEqual(a.corrected, [1, 2, 4, 3])
        self.assertEqual(a.count, 67)
        self.assertEqual(items["all_missing"].count, 144)
        self.assertEqual(items["zero"].count, 0)
        for mode in ("interleaved", "reversed_order"):
            self.assertEqual(items[mode].count, a.count)
        self.assertEqual(items["interleaved"].corrected, a.corrected)
        self.assertEqual(items["reversed_order"].corrected, [1, 4, 2, 3])
        self.assertEqual(items["unknown_both"].count, 4)
        expected = (branch_scan.OUT / "reference-fixture.json").read_bytes()
        self.assertEqual(expected, encoded(examples.expectations()))

    def test_transcript(self):
        accepted = self.parse(self.complete)
        self.assertEqual(accepted.count, self.item.count)
        self.assertEqual(accepted.coefficients, self.item.corrected)
        self.assertEqual(accepted.work, dict(searches=5, visits=40))
        for old, new in (("5 40", "6 40"), ("5 40", "5 39"), ("6,5", "5,6"), (" 67 ", " 68 "),
                         ("1,1,2,2", "1,2,1,2"), ("1,2,4,3", "1,2,4,4"), ("0 complete", "1 complete"),
                         ("1:10", "01:10"), (" 0 0 0", " 0 2 0")):
            with self.subTest(new=new), self.assertRaises(ValueError):
                self.parse(self.complete.replace(old, new))

    def test_caps_fail_closed(self):
        row = "R 0 window - - - - - 0 0 0 0 0 0 0 0"
        self.assertEqual(self.parse(row).status, "window")
        with self.assertRaises(ValueError):
            self.parse(row.replace("- 0 0", "- 0 1"))
        for state in ("timeout", "children", "roots"):
            status = self.parse(f"R 0 {state} - - - - {self.work} {self.meter}")
            self.assertIsNone(status.count)
            self.assertIsNone(status.coefficients)
        for state, event, calls in [
            ("searches", "20000001:7", "20000001 7"),
            ("visits", "1:150000000", "1 150000001"),
            ("timeout", "1:4095", "1 4096"),
        ]:
            prefix = f"R 0 {state} - - - - {event},0:0,0:0,0:0,0:0 "
            self.assertEqual(self.parse(prefix + calls + " 0" * 6).status, state)
            with self.assertRaises(ValueError):
                self.parse(prefix + "1 4" + " 0" * 6)
        with self.assertRaises(ValueError):
            branch_scan.certified(dict(controls=3), {})

    def test_assignment_order_and_provenance(self):
        raw = selection.payload([self.item.request])
        self.assertEqual(raw, self.item.request.query + b"\n")
        self.assertEqual(branch_scan.syntax([self.item.request]), b"S 0 2 0\nE 1\n")
        for bad in ["G mapped-55 30 10 5 13 4", "G fixture 30 10 5 13 11", "G fixture 030 10 5 13 4"]:
            with self.assertRaises(ValueError):
                check.header((bad + "\n").encode(), "fixture")

    def test_coefficient_check_is_separate_from_total(self):
        from .branch_compare import judge
        from factor_scope import digest

        row = dict(number=67, selection="accepted", support="above_floor",
                   coefficients=digest(encoded(self.item.corrected)))
        answer = self.parse(self.complete)
        self.assertEqual(judge(row, answer), "number_and_coefficients")
        self.assertEqual(judge(row | dict(number=68), answer), "different_number")
        self.assertEqual(judge(row | dict(coefficients="0" * 64), answer), "different_coefficients")
        self.assertEqual(judge(row | dict(support="different_projection"), answer), "different_projection")
        self.assertEqual(judge(dict(number=67), answer), "number")
        self.assertEqual(judge(dict(status="window"), answer), "native_unavailable")
        stopped = self.parse("R 0 window - - - - - 0 0 0 0 0 0 0 0")
        self.assertEqual(judge(row, stopped), "reference_window")
