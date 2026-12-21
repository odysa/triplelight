"""Independent file summary and matched suffix acceptance checks."""
import unittest

from . import lengths_words as words
from .lengths_report import (CAPTURES, ROOT, decode, extract, paired, verify_joins,
                             verify_initial, verify_layout, verify_public, verify_words)


class SpillLengths(unittest.TestCase):
    def test_word_limits_and_fallbacks(self):
        limit = words.DENSE
        self.assertEqual(limit, 3_120_183_087)
        self.assertLessEqual(words.cardinality(limit)+words.MAXIMUM, words.WORD)
        self.assertGreater(words.cardinality(limit+1)+words.MAXIMUM-limit-1, words.WORD)
        self.assertEqual(words.optimum(0), 3_345_420_655)
        self.assertLess(8*words.BITS-words.minimum(words.BITS), 7 << 30)
        self.assertGreater(3*((1 << 32)-1)*(1 << 31)+(1 << 32), words.WORD)
        for arm, exact in (("bits", words.BITS), ("dense", words.DENSE)):
            for n in (1, 32, exact, exact+1, words.MAXIMUM):
                for s in (words.minimum(n), 8*n):
                    self.assertEqual(decode(arm, words.encode(arm, n, s)),
                                     (n, s if n <= exact else None))

    def test_every_ordinal_prefix_matches_direct_counting(self):
        total = 0
        for n in range(10000):
            self.assertEqual(words.minimum(n), total)
            total += max(1, ((n << 3).bit_length()+7)//8)

    def test_initial_fixture_and_replay(self):
        data = (ROOT / "lengths-initial.tsv").read_text()
        revised = (ROOT / "lengths.tsv").read_text()
        self.assertEqual(len(verify_initial(data)), 2)
        with self.assertRaises(ValueError):
            verify_initial(revised)
        with self.assertRaises(ValueError):
            verify_joins(data)
        log = ["length-initial "+row for row in data.splitlines()[-6:]]
        log += ["length-check "+row for row in revised.splitlines()[1:]]
        self.assertEqual(extract("\n".join(log), "initial")+"\n", data)

    def test_extractions_and_mutations(self):
        for kind, suffix, verify in (("joins", "", verify_joins), ("words", "-words", verify_words),
                                     ("layout", "-layout", verify_layout), ("public", "-public", verify_public)):
            original = (ROOT / f"lengths{suffix}.tsv").read_text()
            verify(original)
            rows = original.splitlines()
            marker = CAPTURES[kind][0]
            capture = "\n".join("test ... "+marker+row for row in rows[1:])
            self.assertEqual(extract(capture, kind)+"\n", original)
            with self.assertRaises(ValueError):
                extract(capture+" extra", kind)
            with self.assertRaises(ValueError):
                verify("\n".join(rows[:-1]))
            with self.assertRaises(ValueError):
                verify(original+rows[-1])
            first = rows[1].split("\t")
            for i in range(1 if kind == "layout" else len(first)):
                bad = first.copy()
                bad[i] += "1"
                with self.assertRaises(ValueError):
                    verify("\n".join([rows[0], "\t".join(bad), *rows[2:]]))

    def test_two_identical_length_suffixes(self):
        cells = verify_joins((ROOT / "lengths.tsv").read_text())
        self.assertEqual(len(cells), 42)
        witness = paired(cells)
        self.assertEqual(witness["early"], list(range(514,529)))
        self.assertEqual(witness["late"], [513])
        for mode in ("bits", "dense"):
            self.assertEqual(cells["wide", 256, 513, 2][mode]["rows"], 515)
            self.assertEqual(cells["shifted", 256, 513, 16][mode]["rows"], 529)
