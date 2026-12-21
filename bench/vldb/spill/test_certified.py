"""Replay all cap decisions and detect mutations to conserved quantities."""
import unittest

from .certified import HEADER, lower
from .certified_report import check, extract, matched, previous
from .packed import ROOT


class CertifiedGrowth(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.prior = (ROOT / "staged.tsv").read_text()
        cls.text = (ROOT / "certified.tsv").read_text()
        cls.rows = cls.text.splitlines()

    def test_inputs_with_equal_metadata_need_disjoint_capacities(self):
        receipts = check(self.text, self.prior)
        witness = matched(receipts)
        self.assertEqual(witness["wide"], list(range(515, 529)))
        self.assertEqual(witness["shifted"], [513, 514])
        self.assertEqual(len(receipts), 40)
        self.assertEqual(lower(256), 1920)
        self.assertEqual(lower(257), 1928)
        self.assertEqual(lower(8193)-lower(8192), 12)
        # Both directions of the negative ablation are used.
        self.assertEqual(receipts["wide", 468, 513, 1]["covers"]["status"], "limit")
        self.assertEqual(receipts["wide", 185, 513, 16]["fits"]["status"], "limit")

    def test_capture_preserves_sequence_and_validity(self):
        capture = "\n".join("test... certified-check "+row for row in self.rows[1:])
        self.assertEqual(extract(capture)+"\n", self.text)
        for text in (capture+capture, "\n".join(capture.splitlines()[1:]), capture+" extra"):
            with self.assertRaises(ValueError):
                extract(text)
        for i in range(len(HEADER)+1):
            changed = self.rows[1].split("\t")
            changed[i] += "0"
            with self.assertRaises(ValueError):
                check("\n".join([self.rows[0], "\t".join(changed), *self.rows[2:]]), self.prior)
        for lines in (self.rows[:-1], self.rows+[self.rows[-1]], [*self.rows[:-1], self.rows[-2]]):
            with self.assertRaises(ValueError):
                check("\n".join(lines), self.prior)
        self.assertEqual(len(previous(self.prior)), 20)
        with self.assertRaises(ValueError):
            previous(self.prior.replace("staged_packed", "staged_flat"))
