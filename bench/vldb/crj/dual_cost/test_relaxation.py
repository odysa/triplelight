"""Two boundaries on the dual-price guarantee."""

import unittest
from fractions import Fraction
from itertools import combinations


class RelaxationTests(unittest.TestCase):
    def test_frozen_rental_price_has_a_different_integer_minimizer(self):
        def rental(r):
            return max(Fraction(r, 5), Fraction(7, r + 1))

        def posting(i):
            return max(Fraction(i, 5), Fraction(7, i))

        self.assertEqual(min(range(8), key=rental), 5)
        self.assertEqual(min(range(1, 8), key=posting), 6)

    def test_nested_cover_allows_an_impossible_saturated_prefix(self):
        thresholds = (2, 2, 3, 3, 3)
        edges = [(i, -j) for i, t in enumerate(thresholds, 1) for j in range(1, t + 1)]
        vertices = sorted({v for e in edges for v in e})
        cost = next(k for k in range(len(vertices) + 1)
                    if any(all(i in cover or j in cover for i, j in edges)
                           for cover in combinations(vertices, k)))
        self.assertEqual(cost, 3)
        paid, cells, buys = 0, set(), []
        for row, (label, stop) in enumerate(zip("GHHGI", thresholds, strict=True), 1):
            r = len(buys)
            if r >= stop:
                continue
            paid += 1
            cells.add(label)
            u = len(cells)
            if r * (r + 1) < paid * u and (r + 1) ** 2 <= 2 * u ** 2:
                buys.append(row)
            if row == 4:
                self.assertEqual(paid, 2 * u)
        self.assertEqual((paid, buys), (5, [1, 2, 5]))
        self.assertGreater((paid + len(buys) - cost) ** 2, 2 * cost ** 2)

    def test_two_indistinguishable_prefixes_force_a_loss(self):
        def cover(labels, stops, distinct):
            def price(right):
                due = [label for label, end in zip(labels, stops, strict=True) if end > right]
                return right + (len(set(due)) if distinct else len(due))
            return min(map(price, range(max(stops) + 1)))

        stops = (2, 2, 3, 3)
        short = cover("GHHG", stops, True)
        long = cover("GHHGIJKL", stops + (3,) * 4, False)
        self.assertEqual((short, long), (2, 3))
        for prefix in range(16):
            r = 0
            for i, end in enumerate(stops):
                self.assertLess(r, end)
                r += (prefix >> i) & 1
                if r == 3:
                    break
            if r == 3:
                self.assertGreater((2 + r - short) ** 2, 2 * short ** 2)
                continue
            for suffix in range(16):
                paid, slots = 4, r
                for i in range(4):
                    paid += 1
                    slots += (suffix >> i) & 1
                    if slots == 3:
                        break
                self.assertGreater((paid + slots - long) ** 2, 2 * long ** 2)
