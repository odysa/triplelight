"""Fail-closed controls for the native traversal audit."""

import gzip
import unittest
from fractions import Fraction

from .game import certify
from .model import evaluate
from .native import trial
from .physical import budget, paid
from .protocol import RESULTS, indexed


class Layers(unittest.TestCase):
    def test_adverse_mixture(self):
        self.assertEqual(Fraction(certify(32, False)["ratio"]), Fraction(29249, 2264))
        self.assertEqual(Fraction(certify(32, True)["ratio"]), Fraction(481, 31))
        with self.assertRaises(ValueError):
            certify(0, False)

    def test_native_protocol(self):
        rows = gzip.decompress((RESULTS / "native.tsv.gz").read_bytes()).decode("ascii").splitlines()[:4]
        _, world = next(indexed())
        self.assertEqual(len(trial(iter(rows), 0, world)), 4)
        for column in range(len(rows[0].split("\t"))):
            bad = rows[2].split("\t")
            bad[column] += "0"
            with self.subTest(column=column), self.assertRaises(ValueError):
                trial(iter([*rows[:2], "\t".join(bad), *rows[3:]]), 0, world)
        for records in (rows[:-1], reversed(rows), [rows[0]] * 4):
            with self.assertRaises(ValueError):
                trial(iter(records), 0, world)

    def test_work_without_cross_arcs(self):
        self.assertEqual(paid(((0, 2), (1, 2), ()), (0, 1)), (4, 2))
        self.assertEqual(paid(((1, 2), (0, 2), ()), (0, 1)), (4, 11))
        self.assertEqual(budget(3, 4), (208, 272, 1))
        self.assertEqual(budget(3, 5), (496, 608, 2))

    def test_sparse_subsets(self):
        graph = ((1,), (), (0, 1), (), (0,))
        traces = evaluate(graph, (2, 4))
        for row in traces:
            self.assertEqual(row.reached, (3, 3, 1, 0, 2))
            self.assertEqual(row.order, (2, 4, 0, 1))


if __name__ == "__main__":
    unittest.main()
