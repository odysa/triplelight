"""Independently enumerate all endpoint configurations of up to three edges per relation."""

from collections import Counter, defaultdict
from itertools import combinations, combinations_with_replacement, product
from unittest import TestCase

from . import parent_support as support, envelope


def universe(m, n, inverse):
    for edges in combinations(product(range(3), repeat=2), m):
        rows = defaultdict(list)
        for y, z in edges:
            rows[y].append(z)
        h = len(rows)
        profiles = ([tuple(z for y, z in edges)] if inverse
                    else combinations_with_replacement(range(6), n))
        for owners in profiles:
            r = Counter(owners)
            total = max(1, n)
            global_cost = sum(max(1, r[z]) for _, z in edges) if m else total
            active = [sum(max(1, r[z]) for z in targets) for targets in rows.values()]
            yield h, len(r), global_cost, min(total, *active) if active else total, max([total] + active)


class ParentSupport(TestCase):
    def test_sharp_bounds(self):
        for inverse in (False, True):
            for m, n in product(range(4), repeat=2):
                if inverse and m != n:
                    continue
                data = list(universe(m, n, inverse))
                for lo, hi in combinations_with_replacement(range(int(m > 0), m + 1), 2):
                    for d in range(int(n > 0), n + 1):
                        rows = [(g, q, r) for h, k, g, q, r in data if lo <= h <= hi and k >= d]
                        for a, b in [(0, 1), (1, 0), (1, 1), (2, 7)]:
                            low = min(a * g + b * q for g, q, _ in rows)
                            high = max(a * g + b * r for g, _, r in rows)
                            self.assertEqual(support.bound([a, b], [m, n], [lo, hi], d, inverse), (low, high))

    def test_no_information_recovers_previous_result(self):
        for a, b, m, n in product(range(5), repeat=4):
            prior = envelope.optimize([a, b], [(m, n)])
            self.assertEqual(support.bound([a, b], [m, n], [int(m > 0), m], int(n > 0)), prior[:2])

    def test_unbound_fallback_and_small_support(self):
        self.assertEqual(support.bound([0, 1], [3, 99], [3, 3], 99), (1, 99))
        self.assertEqual(support.bound([0, 1], [3, 99], [1, 1], 1), (3, 101))
        self.assertEqual(support.bound([3, 2], [4, 4], [1, 1], 1, True), (20, 20))
        self.assertEqual(support.bound([2, 1], [5, 5], [2, 3], 1, True), (11, 31))
        self.assertEqual(support.bound([2, 1], [5, 5], [2, 3], 4, True), (11, 19))
        self.assertEqual(support.bound([3, 5], [0, 5], [0, 0], 2), (40, 40))

    def test_rejected_margins(self):
        for m, n, left, right, d, inverse in [(0, 0, 0, 1, 0, False), (2, 0, 0, 2, 0, False),
                                            (2, 4, 1, 2, 0, False), (3, 3, 3, 2, 1, False),
                                            (3, 3, 1, 3, 4, True), (3, 4, 1, 3, 2, True)]:
            with self.assertRaises(ValueError):
                support.bound([1, 1], [m, n], [left, right], d, inverse)
