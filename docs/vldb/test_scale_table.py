"""Test projection scope, incomparable variants and failure preservation."""

from unittest import TestCase

from . import scale_table as scale


class ScaleTable(TestCase):
    def test_frontier_ties(self):
        costs = {"a": [1, 2], "b": [1, 2], "c": [2, 1], "d": [1, 3]}
        self.assertEqual(scale.front(costs)["nondominated"], ["a", "b", "c"])

    def test_censored_start(self):
        matrix = scale.table()
        self.assertEqual(len(matrix), 11)
        self.assertEqual([r[0] for r in matrix if r[-1] == "2"], ["A", "B", "C"])
        self.assertEqual([(r[0], r[4]) for r in matrix if r[5] == "--"], [("F runs", "--")])
        self.assertEqual(matrix[4], ["D fixed", "5.918", "117.3", "5.91", "52.6", "58.384", "0"])

    def test_store_denominator(self):
        data = scale.packet()
        data["store"]["rows"] = 100000000
        with self.assertRaisesRegex(ValueError, "production source"):
            scale.prices(data)

    def test_incomplete_cap(self):
        data = scale.packet()
        data["scans"]["timings"]["not_started"] = 0
        with self.assertRaisesRegex(ValueError, "timing denominator"):
            scale.prices(data)

    def test_mixed_disagreement(self):
        data = scale.packet()
        data["launches"]["00-A"]["warm"]["timings"]["total_ns"] = 10**12
        with self.assertRaisesRegex(ValueError, "mixed metrics"):
            scale.prices(data)
