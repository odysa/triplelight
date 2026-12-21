"""Check the temporal relaxation against explicit calendars and all split sets."""
from collections import Counter
from itertools import product
from random import Random
import unittest

from ..oracle.cut import Certificate, FREE
from .checks import _grids
from .intervals import bounds, price
from .offline import _belady, calendar, dynamic
from .temporal import fixed_cost, solve


def score(bundles, mask, h):
    starts = [0, *(i + 1 for i in range(len(bundles) - 2) if mask & (1 << i)), len(bundles) - 1]
    total = -(len(starts) - 2) * h
    for i, j in zip(starts, starts[1:]):
        union = Counter()
        for bundle in bundles[i:j + 1]:
            union |= Counter(bundle)
        total += sum(union.values())
    return total


def literal_cost(bundles, prices, unit):
    last = {}
    total = 0
    for i, need in enumerate(bundles):
        for role, amount in need.items():
            for token in range(amount):
                key = role, token
                total += prices[i]
                total += min(unit, sum(prices[last[key] + 1:i])) if key in last else unit
                last[key] = i
    return total


class IntervalTests(unittest.TestCase):
    def test_worst_splits_are_an_exact_calendar_price(self):
        rng = Random(771583)
        for _ in range(240):
            capacity = rng.randrange(8)
            bundles = []
            for _ in range(rng.randrange(2, 9)):
                left = rng.randrange(capacity + 1)
                right = rng.randrange(capacity - left + 1)
                bundles.append({(0, rng.randrange(3)): left, (1, rng.randrange(3)): right})
            bill, marks = price(bundles, capacity)
            self.assertEqual(bill, _belady(bundles, capacity))
            self.assertEqual(bill, score(bundles, sum(1 << (i - 1) for i in marks), capacity))
            self.assertEqual(bill, max(score(bundles, m, capacity) for m in range(1 << (len(bundles) - 2))))

    def test_priced_cut_is_the_minimum_of_all_literal_token_paths(self):
        rng = Random(91422)
        n = 0
        for i, (rows, certs, _) in enumerate(_grids()):
            if i % 7:
                continue
            unit = rng.randrange(1, 11)
            prices = [rng.randrange(unit + 1) for _ in rows]
            h = rng.randrange(1, 4)
            options = [[(x, y) for x, y in certs[p].points if x + y <= h] for p in rows]
            if not all(options):
                self.assertIsNone(bounds(rows, certs, h))
                continue
            got, _ = solve(rows, options, h, prices, unit)
            costs = []
            for schedule in product(*options):
                bundles = [{(0, s): a, (1, t): b} for (s, t), (a, b) in zip(rows, schedule)]
                value = literal_cost(bundles, prices, unit)
                self.assertEqual(fixed_cost(bundles, prices, unit), value)
                costs.append(value)
            self.assertEqual(got, min(costs) - h * sum(prices))
            self.assertLessEqual(got, unit * dynamic(rows, certs, h))
            n += 1
        self.assertGreater(n, 100)

    def test_even_all_mixtures_can_fall_short(self):
        rows = [(0, 0), (1, 1), (0, 1), (1, 0), (0, 0)]
        certs = {(s, t): Certificate.witnesses(2 - s, 2 - s) for s, t in rows}
        self.assertEqual(dynamic(rows, certs, 2), 6)
        self.assertEqual(calendar(rows, certs, 2), 6)
        a = [{(1, t): 2 - s} for s, t in rows]
        b = [{(0, s): 2} if not s else {(1, t): 1} for s, t in rows]
        self.assertEqual([score(a, i, 2) for i in range(8)], [4, 5, 6, 5, 4, 4, 5, 4])
        self.assertEqual([score(b, i, 2) for i in range(8)], [4, 5, 4, 5, 5, 6, 5, 6])
        result = bounds(rows, certs, 2)
        self.assertEqual((result.lower, result.upper), (5, 6))
        exact = bounds(rows, certs, 2, branches=31)
        self.assertEqual((exact.lower, exact.upper), (6, 6))

    def test_each_branch_is_an_occurrence_even_for_duplicate_pairs(self):
        rng = Random(97032)
        for _ in range(90):
            rows = [(rng.randrange(2), rng.randrange(3)) for _ in range(6)]
            c = {p: Certificate.witnesses(rng.randrange(1, 7), rng.randrange(1, 7),
                                           [(rng.randrange(1, 4), rng.randrange(1, 4))]) for p in rows}
            h = rng.randrange(2, 8)
            cost = calendar(rows, c, h)
            interval = bounds(rows, c, h, passes=3, branches=5)
            if cost is None:
                self.assertIsNone(interval)
            else:
                self.assertLessEqual(interval.lower, cost)
                self.assertLessEqual(cost, interval.upper)
                self.assertLessEqual(interval.branches, 5)
                self.assertLessEqual(interval.cuts, 33)

    def test_empty_free_infeasible_and_scaled_coordinates(self):
        self.assertEqual(bounds([], {}, 0).upper, 0)
        self.assertEqual(bounds([(1, 2)], {(1, 2): FREE}, 0).lower, 0)
        rows = [(0, 1), (2, 3), (0, 1)]
        scale = 10 ** 9
        certs = {(0, 1): Certificate.witnesses(3 * scale, 5 * scale),
                 (2, 3): Certificate.witnesses(2 * scale, 8 * scale)}
        self.assertIsNone(bounds(rows, certs, 3 * scale - 1))
        result = bounds(rows, certs, 3 * scale, branches=1)
        self.assertEqual((result.lower, result.upper), (7 * scale, 7 * scale))
        with self.assertRaises(ValueError):
            bounds(rows, certs, 1, passes=0)
