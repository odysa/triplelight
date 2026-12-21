"""The packed spill check must retain controls, refusals and cleanup evidence."""
import unittest

from .packed import ROOT
from .packed_report import HEADER, check, extract


class PackedLedger(unittest.TestCase):
    def setUp(self):
        self.text = (ROOT / "packed.tsv").read_text()
        self.lines = self.text.splitlines()

    def test_replay_after_cargo_prefixes(self):
        log = "\n".join("test ... record-check " + row.replace("\t", " ")
                        for row in self.lines[1:])
        self.assertEqual(extract(log) + "\n", self.text)
        self.assertEqual(len(self.lines), 67)
        counts = check(self.text)
        for record in counts.values():
            self.assertEqual((record["ok"], record["limit"]), (16, 6))
        self.assertLess(counts["typed"]["spill"], counts["tag"]["spill"])
        self.assertLess(counts["tag"]["spill"], counts["raw"]["spill"])

    def test_record_reordering_is_harmless_but_omissions_and_duplicates_fail(self):
        self.assertEqual(check("\n".join(self.lines[:1] + self.lines[:0:-1])), check(self.text))
        with self.assertRaises(ValueError):
            check("\n".join(self.lines[:-1]))
        with self.assertRaises(ValueError):
            check(self.text + self.lines[-1])

    def test_every_field_in_the_first_failure_is_significant(self):
        fields = self.lines[1].split("\t")
        self.assertEqual(fields[5], "limit")
        for i, name in enumerate(HEADER):
            changed = fields.copy()
            changed[i] = str(int(changed[i]) ^ 1) if changed[i].isdigit() else changed[i] + "*"
            with self.subTest(column=name), self.assertRaises(ValueError):
                check("\n".join([self.lines[0], "\t".join(changed), *self.lines[2:]]))

    def test_malformed_or_missing_capture_is_not_silently_truncated(self):
        for log in ("test result: ok.", "record-check a b c"):
            with self.assertRaises(ValueError):
                extract(log)
