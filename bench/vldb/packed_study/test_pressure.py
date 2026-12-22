"""Exhaustive small grouping frontiers and explicit capacity failures."""
from itertools import accumulate, product
import unittest

from pressure import Source, actual, replay
from pressure_check import candidates, missing, verify


def legal(axis, window, cap):
    i, a, b, j = window
    for mask in range(1 << (j-i-1)):
        points = [i] + [k for k in range(i+1,j) if mask & (1 << (k-i-1))] + [j]
        groups = list(zip(points, points[1:]))
        if any(axis[hi] - axis[lo] > cap for lo, hi in groups):
            continue
        rows = [actual(axis, window, lo, hi) for lo, hi in groups]
        width = max(r.temporary for r in rows)
        table = max(r.table for r in rows)
        yield width + table, sum(r.slices for r in rows), len(groups), table, width


class Pressure(unittest.TestCase):
    def test_need_separate_allocations_or_an_extra_call(self):
        axis = (0, 123, 182, 241, 364)
        source = Source(axis, (0, 2, 3, 4), 123)
        self.assertEqual(source.solve(3)[:5], (155, 2, 3, 32, 123))
        self.assertEqual(source.solve(4)[:5], (123, 0, 4, 0, 123))
        with self.assertRaises(ValueError):
            source.solve(3, 0)

    def test_true_hit_needs_no_temporary(self):
        axis = (0, 90, 240, 290)
        self.assertEqual(Source(axis, (0, 0, 3, 3), 180).solve(3)[:5], (0, 0, 3, 0, 0))
        self.assertEqual(replay(axis, (0, 3), (0, 3), 180), (180, 0, 0, 0, 0))

    def test_regrouping_without_more_calls(self):
        axis = (0, 59, 118, 177, 236, 295, 354)
        self.assertEqual(replay(axis, (1, 6), (5, 6), 200)[:4], (200, 177, 118, 2))
        self.assertEqual(replay(axis, (1, 5), (5, 6), 200)[:4], (200, 177, 118, 2))

    def test_all_small_frontiers(self):
        seen = set()
        for n in range(1, 5):
            for widths in product((19, 59, 91), repeat=n):
                axis = tuple(accumulate(widths, initial=0))
                caps = {v-u for u in axis for v in axis if v-u >= max(widths)}
                for a in range(n):
                    for b in range(a+1, n+1):
                        window = (0, a, b, n)
                        for cap in caps:
                            source = Source(axis, window, cap)
                            truth = tuple(legal(axis, window, cap))
                            minimum = min(x[2] for x in truth)
                            frontier = list(candidates(axis, window, cap, minimum+1))
                            low = min(x[1] for x in truth if x[2] == minimum)
                            for limit, maximum in ((minimum, 4), (minimum, low), (minimum + 1, 4)):
                                plan = source.solve(limit, maximum)
                                verify(source, plan, frontier, limit, maximum)
                                oracle = min(x for x in truth if x[2] <= limit and x[1] <= maximum)
                                self.assertEqual(plan[:5], oracle)
                                seen.add(plan.descriptors)
                            again = replay(axis, (0, n), (a, b), cap)
                            self.assertEqual((again.calls, again.exact), missing(axis, (0,n), (a,b), cap))
        self.assertEqual(seen, {0, 2, 3, 4})
