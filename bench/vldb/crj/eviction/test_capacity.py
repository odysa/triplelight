"""Check clipped segment credits and price-axis cuts on independent instances."""
from itertools import product
from random import Random
import unittest

from ..oracle.cut import Certificate, FREE
from . import envelope, temporal
from .offline import calendar
from .segments import combine, partition
from .test_intervals import literal_cost


class CapacityTests(unittest.TestCase):
    def test_gaps_and_disjoint_boundaries(self):
        rows = [(1, 1), (2, 2), (1, 3)]
        c = {p: Certificate.witnesses(2, 5) for p in rows}
        chunks = list(partition(rows, c, 4, width=1))
        self.assertEqual([part["credit"] for part in chunks], [0, 0, 2])
        self.assertEqual(combine(chunks)["lower"], 4)
        self.assertEqual(calendar(rows, c, 4), 4)
        self.assertIsNone(combine(partition(rows, c, 1, width=2)))
        with self.assertRaisesRegex(ValueError, "gap"):
            combine(chunks[1:])

    def test_segmented_intervals_contain_offline_optimum(self):
        rng = Random(74271)
        for _ in range(150):
            rows = [(rng.randrange(3), rng.randrange(3)) for _ in range(7)]
            certs = {p: Certificate.witnesses(rng.randrange(1, 5), rng.randrange(1, 5),
                                              [(rng.randrange(1, 3), rng.randrange(1, 3))])
                     for p in rows}
            h = rng.randrange(1, 8)
            exact = calendar(rows, certs, h)
            for width in (1, 2, 5, 8):
                result = combine(partition(rows, certs, h, width=width, passes=2))
                if exact is None:
                    self.assertIsNone(result)
                else:
                    self.assertEqual(result["pairs"], len(rows))
                    self.assertLessEqual(result["lower"], exact)
                    self.assertGreaterEqual(result["upper"], exact)

    def test_area_equals_all_explicit_calendar_costs(self):
        rng = Random(573131)
        for _ in range(150):
            rows = [(rng.randrange(3), rng.randrange(3)) for _ in range(6)]
            options = []
            for _ in rows:
                cert = Certificate.witnesses(rng.randrange(1, 5), rng.randrange(1, 5),
                                             [(rng.randrange(1, 3), rng.randrange(1, 3))])
                options.append(cert.points if rng.random() > .15 else FREE.points)
            unit = rng.randrange(1, 9)
            p = [rng.randrange(unit + 1) for _ in rows]
            cases = []
            for witness in product(*options):
                bundle = [{(0, s): x, (1, t): y} for (s, t), (x, y) in zip(rows, witness)]
                cases.append(literal_cost(bundle, p, unit))
            value, _ = envelope.solve(rows, options, 6, p, unit)
            self.assertEqual(value, min(cases) - 6 * sum(p))
            self.assertEqual(value, temporal.solve(rows, options, 6, p, unit)[0])

    def test_nonuniform_gaps_and_large_coordinates(self):
        rows = [(0, 0), (0, 1), (0, 2), (0, 3), (0, 4)]
        options = [((size, 0),) for size in (4, 7, 2, 10, 6)]
        for p in ([0] * 5, [10**8] * 5, [10**8, 0, 0, 3, 6]):
            answer = envelope.solve(rows, options, 10, p, 10**8)
            self.assertEqual(answer, temporal.solve(rows, options, 10, p, 10**8))
        options = [((10**9, 0),) for _ in rows]
        self.assertEqual(envelope.solve(rows, options, 10**9, [0] * 5, 1)[0], 10**9)
