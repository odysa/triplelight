"""Exhaust every small set of witness ranks and the conditional probe law."""

from collections import Counter
from fractions import Fraction
from itertools import combinations
import json
import unittest

from . import role_overlap as scan


class Order(unittest.TestCase):
    def test_all_witnesses(self):
        for n in range(10):
            for k in range(n+1):
                oldest, newest = Counter(), Counter()
                for positions in combinations(range(1, n+1), k):
                    row = scan.audit([[0, 3, n, n, n, *positions]])
                    oldest[row["insertion"]] += 1
                    newest[row["newest"]] += 1
                self.assertEqual(oldest, newest)
                count = sum(oldest.values())
                self.assertEqual(row["low"], min(oldest))
                self.assertEqual(row["high"], max(oldest))
                self.assertEqual(row["mean"], Fraction(sum(oldest.elements()), count))
                for rank in range(n+2):
                    self.assertEqual(scan.probability(n, k, rank), Fraction(oldest[rank], count))

    def test_impossible_histories(self):
        for entries in ([[1, 5, 5, 5, 6]], [[0, 4, 2, 3, 1]],
                        [[0, 5, 1, 1, 3, 1, 1]], [[0, 3, 2, 5, 3, 3]],
                        [[1, 0, 2, 4, 3], [1, 0, 1, 4, 3]]):
            with self.subTest(entries=entries), self.assertRaises(ValueError):
                scan.audit(entries)

    def test_frozen(self):
        data = json.loads(scan.PACKET.read_bytes())
        summary = scan.verify(data)
        self.assertEqual(sum(r["n"] for r in summary.values()), 552)
        panel = summary["panels"]
        self.assertEqual((panel["insertion_wins"], panel["newest_wins"]), (24, 24))
        self.assertEqual(panel["steady"], 63616)
        self.assertEqual(panel["transient"], 66176)
        lines = data["panels"]["joint-citations"]
        expected = scan.decode(lines)["Marks", 0]
        self.assertEqual(expected["fresh"] + expected["insertion"], 139709)
        self.assertEqual(expected["fresh"] + expected["newest"], 119202)
        first, _ = lines[0].split("|")
        lines[0] = first+"|[]"
        with self.assertRaises(ValueError):
            scan.decode(lines)
