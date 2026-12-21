"""Finite tests before generating the four registered terminal workloads."""
from itertools import permutations, product
import unittest

from admission_model import simulate
from output_schedule import Trace
from terminal_audit import audit, boundary
from terminal_schedule import compare, delivery


class Terminals(unittest.TestCase):
    def test_view_guard_per_span(self):
        for n in range(1, 200):
            labels = tuple(range(0, 2*n, 2))
            # A terminal appended to the partial last page takes no new staged view.
            count, direct, blocked = delivery(labels, n*512-1, True, True, True)
            self.assertEqual((direct, blocked), (bool(n%64), not n%64))
            self.assertEqual(count, n+int(direct))
            # A new physically separate page always pays for a final view.
            self.assertEqual(delivery(labels+(2*n,), n*512, True, True, True),
                             (n+1, True, False))

    def test_actual_dyadic_boundary(self):
        plans = compare(boundary(), audit)
        base = plans["baseline"]
        self.assertEqual((base["pairs"], base["calls"]), (18, 38))
        for key in ("unguarded", "early-direct", "natural-direct"):
            self.assertEqual(plans[key]["calls"], 39)
        guard = plans["guarded"]
        self.assertEqual((guard["calls"], guard["denied"], guard["guarded_bytes"]), (38, 1, 512))
        self.assertEqual(guard["inserted"], 225192)

    def test_independent_intervals_and_bytes(self):
        for order in permutations(range(4)):
            for widths in product((63, 613), repeat=4):
                source = Trace(order, widths)
                plans = compare(source, audit)
                baseline = simulate(source, "size", False)
                self.assertEqual(baseline["calls"], plans["baseline"]["calls"])
                self.assertEqual(baseline["inserted"], plans["baseline"]["inserted"])
                self.assertEqual(plans["natural"], {**plans["guarded"], "bitmap": 0})

    def test_early_is_distinct_from_staged_occupancy(self):
        # Forty full-size bodies fit, the next one causes a forced split.
        source = Trace(tuple(range(41)), (6207,)*41)
        plans = compare(source, audit)
        self.assertEqual(plans["baseline"]["pairs"], 2)
        self.assertEqual(plans["natural-direct"]["pairs"], 1)
        self.assertEqual(plans["guarded"]["earlier"], 1)
        self.assertLess(plans["guarded"]["inserted"], plans["natural"]["inserted"])
