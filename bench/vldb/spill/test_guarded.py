"""Verify both the short-row repair and the capacity counterexample."""
import unittest

from .guarded import HEADER, forecast
from .guarded_plan import complete
from .guarded_report import advance, check, extract
from .packed import ROOT


class GuardedGrowth(unittest.TestCase):
    def test_only_success_unwind_was_missing(self):
        repaired = 0
        for source, row in zip(forecast(), complete(), strict=True):
            self.assertEqual(len(row), len(HEADER))
            if row != source:
                repaired += 1
                i = HEADER.index("unwound")
                self.assertEqual(row[3], "ok")
                self.assertEqual(row[i], 0)
                self.assertEqual(row[:i]+row[i+1:], source)
        self.assertEqual(repaired, 23)

    def test_empty_next_pair_can_separate_capacities(self):
        # Three mandatory outputs, ordinary slots cost three and have
        # two units of header. A later file can only coexist with three.
        self.assertEqual(advance(0, 3, 13, 3, 2), 3)
        self.assertEqual(advance(0, 3, 16, 3, 2), 4)
        self.assertEqual(advance(0, 3, 16, 3, 2, 3), 3)
        self.assertIsNone(advance(4, 3, 9, 3, 2))
        self.assertEqual(advance(3, 3, 9, 3, 2), 3)

    def test_outcome_and_both_control_revisions(self):
        before = check((ROOT / "guarded-before.tsv").read_text(), True)
        text = (ROOT / "guarded.tsv").read_text()
        after = check(text, False)
        self.assertEqual(len(before), 42)
        self.assertEqual(len(after), 63)
        self.assertEqual(after["narrow", 257, "packed"], "limit")
        self.assertEqual(after["narrow", 257, "guarded"], "ok")
        log = "\n".join("test ... growth-check " + line.replace("\t", " ")
                        for line in text.splitlines()[1:])
        self.assertEqual(extract(log)+"\n", text)
        for changed in (text.replace("57600", "57601"), text.replace("limit", "ok"),
                        text.replace("guarded", "packed"), text+text.splitlines()[-1],
                        "\n".join(text.splitlines()[:-1])):
            with self.assertRaises(ValueError):
                check(changed, False)
