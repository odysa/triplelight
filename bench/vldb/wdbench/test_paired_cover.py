from itertools import product
from random import Random
import unittest

from paired_cover import Cover, bounded, column, coverage, dominates, optimum, threshold
from paired_witness import brute, verify


class OrderedCover(unittest.TestCase):
    def test_hypothetical_row_inclusive_endpoints(self):
        key = 2, 3
        p, o = key
        for role, fence, s in product(range(2), product(range(1, 5), repeat=3), range(1, 7)):
            row = (o, s, p) if role else (p, o, s)
            self.assertEqual(row <= fence, s <= threshold(fence, key, role))
        with self.assertRaises(ValueError):
            column([0, 2], 0, iter(((2, 3, 1), (2, 3, 2))), key, 0)

    def test_disjoint_touching_and_repeated_bounds(self):
        columns = [[(2, 3), (2, 2), (4, 1)], [(1, 2), (2, 3), (3, 4)]]
        self.assertEqual(list(coverage(columns)), [(0, 0), (0, 1), (2, 2)])
        result, _, _ = bounded(columns, 3, 5)
        self.assertEqual(result.charge, brute(columns, 3, 5))
        self.assertEqual(bounded([[], columns[0]], 3, 5)[0].charge, 0)

    def test_small_frontier_matches_all_subsets(self):
        rng = Random(4321)
        for _ in range(480):
            columns = []
            for i in range(2):
                highs = sorted(rng.choices(range(8), k=rng.randrange(1, 6)))
                columns.append([(h, rng.randint(1, 5)) for h in highs])
            for call in (0, 1, 7):
                route, peak, states = bounded(columns, call, cap=6)
                self.assertLessEqual(peak, states)
                self.assertEqual(route.charge, route.physical(columns, 6).score(call))
                self.assertEqual(route.charge, brute(columns, call, cap=6))
                floor, striped = optimum(columns, call), optimum(columns, call, stripe=6)
                self.assertEqual(floor.charge, brute(columns, call, cap=100))
                self.assertLessEqual(floor.charge, route.charge)
                self.assertLessEqual(route.charge, striped.physical(columns, 6).score(call))
                self.assertLessEqual(striped.physical(columns, 6).score(call), striped.charge)
                for a, b in coverage(columns):
                    self.assertTrue(route.chosen[0][a] or route.chosen[1][b])

    def test_restart_dominance_and_tightness(self):
        cap, price = 4, 5

        def extension(used, widths):
            calls = 0
            for width in widths:
                if not width:
                    used = 0
                else:
                    if not used or used + width > cap:
                        calls += 1
                        used = 0
                    used += width
            return calls

        for x, y in product(range(cap + 1), repeat=2):
            if not x and y:
                self.assertFalse(dominates((x, 0), (y, 0), 2 * price, price))
                continue
            extra = price * int(x > y > 0)
            self.assertTrue(dominates((x, 0), (y, 0), extra, price))
            worst = max(extension(x, widths) - extension(y, widths)
                        for widths in product(range(cap + 1), repeat=4))
            self.assertEqual(price * worst, extra)

    def test_duplicate_producers_are_suppressed(self):
        columns = [[(2, 1), (4, 9)], [(1, 9), (4, 1)]]
        result, _, _ = bounded(columns, 0)
        rows = [[(1, 0), (2, 0), (3, 1)], [(1, 0), (2, 1), (3, 1)]]
        self.assertEqual(verify(rows, columns, result, 0), 1)
        with self.assertRaises(ValueError):
            verify(rows, columns, Cover(result.charge, ([0, 0], [0, 1])), 0)
        with self.assertRaises(ValueError):
            verify([rows[0], rows[1][1:]], columns, result, 0)
