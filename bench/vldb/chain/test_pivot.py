"""Sharp prices, nontrivial return cycles and receipt corruption."""

import gzip
import unittest
from dataclasses import replace

from .paid import pilot
from .pivot import Cost, certify, geometry
from .pivot_native import trial
from .pivot_plan import PUBLIC, roster, witness


class Pivots(unittest.TestCase):
    def test_promotions_both_directions(self):
        q = 12
        for r in (1, 5, 6, 11):
            for case in ("heads", "fork", "saturated"):
                graph, seeds, _ = witness(q, r, case)
                start = pilot(graph, seeds)
                g = geometry(graph, seeds, start)
                self.assertTrue(start.close)
                if case == "fork":
                    self.assertEqual(g.returns - g.heads, r * (r + 1) // 2 - 1)
                elif case == "heads":
                    self.assertEqual(g.heads - g.returns, r * (min(6, r) - 1))
                else:
                    self.assertEqual(g.heads - g.n, r * q)

    def test_cycles_require_internal_pivots(self):
        graph = ((2,), (3,), (1,), (0,))
        seeds = tuple(range(4))
        start = pilot(graph, seeds)
        self.assertEqual(start.reactivated, 0b11)
        self.assertEqual(start.returned, 0b1111)
        self.assertEqual(geometry(graph, seeds, start), Cost(2, 2, 2, 2, 0))
        with self.assertRaises(ValueError):
            geometry(graph, seeds, replace(start, returned=0))

    def test_inspection_can_lose_to_both_fixed_arms(self):
        graph = ((1, 2, 3, 4, 5), (3,), (1,), (1,), (1,), (0,), (0, 2, 3, 4))
        seeds = tuple(range(7))
        g = geometry(graph, seeds, pilot(graph, seeds))
        self.assertEqual(g, Cost(5, 3, 10, 1, 0))
        certify(7, g)
        self.assertEqual(g.returns, g.heads)
        self.assertEqual(g.pick(), ("heads", 6))

    def test_priced_receipt(self):
        _, world = next(roster())
        rows = gzip.decompress((PUBLIC / "native.tsv.gz").read_bytes()).decode("ascii").splitlines()[:4]
        trial(iter(rows), 0, world)
        for column in (-2, -3, -4, -5, -6):
            fields = rows[-1].split("\t")
            fields[column] += "0"
            with self.subTest(column=column), self.assertRaises(ValueError):
                trial(iter([*rows[:3], "\t".join(fields)]), 0, world)


if __name__ == "__main__":
    unittest.main()
