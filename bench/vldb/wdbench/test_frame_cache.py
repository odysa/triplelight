"""Exhaust frame intervals and compare to the endpoint and credit dynamic programs."""
from itertools import accumulate, combinations, product
from random import Random
import unittest

from frame_cache import Domain, Hit, decision, frontier
from cache_quota import BOUNDS, RULES, ranges
from cache_check import check_options


def partitions(axis, first, end, cap):
    """Minimize calls over every cut, independently of either greedy direction."""
    best = {first: 0}
    for stop in range(first+1, end+1):
        best[stop] = min(1 + best[i] for i in range(first, stop) if axis[stop]-axis[i] <= cap)
    return best.get(end, 0)


def enumerate_options(axis, bounds, hits, header, whole=False):
    cost = []
    spans = [bounds] if whole else combinations(range(bounds[0], bounds[1]+1), 2)
    for a, b in spans:
        if a >= b or not hits:
            continue
        gain = saved = 0
        charge = header + axis[b] - axis[a]
        for hit in hits:
            left, right = hit.demand
            gain += partitions(axis, left, right, hit.cap)
            gain -= partitions(axis, left, min(a, right), hit.cap)
            gain -= partitions(axis, max(b, left), right, hit.cap)
            for rank in range(*hit.visible):
                if a <= rank < b:
                    saved += axis[rank+1] - axis[rank]
        cost.append((gain, charge, saved))
    return cost


def exhaustive(options, limit):
    costs = {}
    for picks in product(*[[(0, 0, 0), *rows] for rows in options]):
        benefit, charged, saved = (sum(x) for x in zip(*picks))
        if saved and charged <= limit:
            costs[benefit] = min(costs.get(benefit, limit+1), charged)
    return costs


def random_span(rng, length):
    return tuple(sorted(rng.choices(range(length+1), k=2)))


class FrameIntervals(unittest.TestCase):
    def test_all_static_subintervals(self):
        rng = Random(7001)
        for _ in range(160):
            n = rng.randrange(2, 8)
            axis = tuple(accumulate([0]+[rng.randint(1, 5) for _ in range(n)]))
            capacity = rng.randrange(3, 50)
            sets, reduced = [], []
            for _ in range(3):
                bounds = random_span(rng, n)
                hits = [Hit(random_span(rng, n), random_span(rng, n), rng.randrange(5, 16))
                        for _ in range(rng.randrange(1, 5))]
                whole = not rng.randrange(5)
                expected = enumerate_options(axis, bounds, hits, 3, whole)
                verified = check_options(axis, Domain(axis, *bounds), hits, 3)
                items = verified["whole" if whole else "partial"]
                for row in items:
                    self.assertIn(row, expected)
                for positive in (False, True):
                    for gain in {e[0] for e in expected}:
                        def price(rows):
                            return min((q for g, q, s in rows if g == gain and (s or not positive)),
                                       default=None)
                        self.assertEqual(price(expected), price(items))
                sets.append(expected)
                reduced.append(items)
            self.assertEqual(exhaustive(sets, capacity),
                             {g: q for g, q, _, _ in frontier(reduced, capacity)})

    def test_nonuniform_clips_and_disjoint_hits(self):
        axis = [0, 11, 18, 20, 21, 31, 42]
        hits = [Hit((0, 6), (0, 2), 42), Hit((0, 6), (4, 6), 42)]
        options = Domain(axis, 1, 5).options(hits, 6)
        # The shortest charged clip is invisible. A different one is needed
        # to certify at least one byte saved, and either choice adds calls.
        self.assertEqual(options, [(-2, 7, 0), (-2, 13, 7)])
        self.assertEqual(decision(frontier([options], 30), 13, 2, 2)["best"]["calls"], 4)
        self.assertFalse(frontier([options], 12))

    def test_neutral_and_strict_differ(self):
        options = [[(0, 9, 1), (1, 14, 5)], [(2, 11, 0)], [(-1, 3, 1)]]
        actions = frontier(options, 32)
        answer = decision(actions, 14, 4, 3)
        self.assertEqual((answer["neutral"], answer["strict"]), (14, 20))
        self.assertEqual(answer["best"]["calls"], 3)
        with self.assertRaisesRegex(ValueError, "exceeds"):
            Domain([0, 2], 0, 1).options([Hit((0, 1), (0, 1), 1)], 1)

    def test_dominated_invisible_alternative_is_still_attainable(self):
        # The initial checker mistook an 8-byte zero-saving option for an
        # invalid minimum because a visible option cost 7 with the same gain.
        axis = (0, 5, 9, 13, 18, 22, 23)
        hits = [Hit((2, 4), (3, 4), 8), Hit((2, 3), (4, 6), 9),
                Hit((0, 2), (5, 5), 13), Hit((3, 4), (1, 6), 15)]
        result = check_options(axis, Domain(axis, 0, 5), hits, 3)["partial"]
        self.assertIn((0, 7, 8), result)
        self.assertIn((0, 8, 0), result)

    def test_ranges_and_explicit_censor(self):
        rng = Random(170)
        for _ in range(40):
            n = 48
            a = sorted(rng.randrange(1, n+1) for _ in range(n+1))
            b = list(accumulate((x + rng.randrange(5) for x in a), max))
            def lookup(i):
                return {key: {rule: dict(neutral=cost[i], strict=cost[i]+1) for rule in RULES}
                        for key, cost in zip(BOUNDS, [a, b])}
            for cap in (3, 100):
                classes, checked = ranges(n, [0, n], lookup, cap=cap)
                self.assertLessEqual(len(checked), cap)
                for name, bands in classes.items():
                    for lo, hi, result in bands:
                        if result == "censored":
                            self.assertEqual(cap, 3)
                            continue
                        for q in range(lo, hi+1):
                            offset = int(name.endswith("strict"))
                            expected = ("guaranteed" if q >= b[q]+offset else
                                        "excluded" if q < a[q]+offset else "ambiguous")
                            self.assertEqual(result, expected)
