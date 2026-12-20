"""Mixed costs, fixed price curves and incompatible optimal schedules."""
from fractions import Fraction
from itertools import product
from math import isqrt
import unittest

from ..oracle.cut import minimum
from ..oracle.graph import Graph, offline
from .check import compare
from .exhaustive import DEMANDS, brute, varied_price
from .mixed import ALPHAS, curve, square
from .model import Prices


class Mixed(unittest.TestCase):
    def test_new_price_endpoints(self):
        for a, b in ((False, 1), (0, 0), (1, -1), (2, 1 << 64)):
            with self.assertRaises(ValueError):
                Prices(alpha=a, beta=b)
        graph = Graph(range(3), [(0, 1), (1, 0)])
        direct = offline(graph, DEMANDS, True, False)
        delivery, _ = compare(graph, DEMANDS, True, False, False, prices=Prices(alpha=0, beta=1))
        self.assertEqual(delivery["memo"]["paid"], delivery["memo"]["events"])
        self.assertEqual(delivery["union"]["events"], delivery["memo"]["events"])
        self.assertEqual(delivery["bound"]["lower"], minimum(direct.one_sided).cost)
        row, _ = compare(graph, DEMANDS, True, False, False, prices=Prices(beta=1))
        stats = row["union"]
        # One posting is fully funded but its private token goes unused.
        self.assertEqual((stats["items"], stats["funded"], stats["dual"], stats["paid"]), (6, 7, 7, 13))

    def test_partial_credit_against_all_vectors(self):
        for edges in ([(0, 1), (1, 0)], [(0, 2), (1, 2), (2, 2)], [(1, 1), (0, 1), (1, 2)]):
            graph = Graph(range(3), edges)
            for inverse, tariffs in product((False, True), (Prices(beta=2, price=varied_price),
                                                           Prices(alpha=3, beta=4, width=2))):
                expected, _ = brute(graph, inverse, tariffs)
                for (plus, meet), cost in expected.items():
                    row, _ = compare(graph, DEMANDS, plus, inverse, meet, prices=tariffs)
                    self.assertEqual((row["bound"]["lower"], row["bound"]["upper"]), (cost, cost))
                    self.assertEqual(row["bound"]["closure_vertices"], 0)

    def test_square_tradeoff_complete_frontier(self):
        for n in (9, 16, 25):
            k = isqrt(n)
            hub = 2*n
            fan = range(3*n+1, 3*n+k+1)
            edges = ([(s, hub) for s in range(n)] + [(hub, v) for v in range(2*n+1, 3*n+1)]
                     + [(v, n+t) for v in fan for t in range(n)])
            graph = Graph(range(3*n+k+1), edges)
            plans = [square(n, m) for m in range(n+1)]
            best_u, best_d = (min(col) for col in zip(*plans))
            self.assertEqual((best_u, best_d), (4*n+1, n*(2*k+1)))
            for u, d in plans:
                self.assertGreaterEqual(max(Fraction(u, best_u), Fraction(d, best_d)), Fraction(k, 8))
            for inverse, meeting in product((False, True), repeat=2):
                pairs = [(i, n+i) for i in range(n)]
                if inverse:
                    pairs = [(t, s) for s, t in pairs]
                def solve(tariff):
                    row, _ = compare(graph, pairs, True, inverse, meeting, prices=tariff)
                    self.assertFalse(row["positive"])
                    self.assertTrue(row["bound"]["exact"])
                    expected = min(u * tariff.alpha + d * tariff.beta for u, d in plans)
                    self.assertEqual(row["bound"]["lower"], expected)
                    return row
                unit = dict(solve(Prices()), prefix_opt=best_d)
                rows = [solve(Prices(alpha=a, beta=1)) for a in ALPHAS]
                curve(unit, rows)
                balanced = solve(Prices(alpha=k, beta=1))["union"]
                self.assertLessEqual(balanced["items"], 2*k*best_u)
                self.assertLessEqual(balanced["events"], 2*k*best_d)
                rows[-1]["bound"]["lower"] *= 2
                with self.assertRaises(ValueError):
                    curve(unit, rows)
