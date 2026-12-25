"""Exhaustive and adversarial controls for cross-query coefficient tests."""

from collections import defaultdict
from itertools import product
import unittest

from .conditional import Segment, assessment
from .coefficients import counted, valid
from .frontier import Profile, contains
from .test_frontier import allocations


def expand(segment):
    """Enumerate every occurrence assignment in the independent interval relaxation."""
    outcomes = defaultdict(set)
    units = range(1, segment.cap + 1)
    boosts = tuple(product(range(segment.degree), repeat=segment.active))
    for weights in product(units, repeat=segment.active + segment.missing):
        active = weights[:segment.active]
        absent = sum(weights[segment.active:])
        for arrangement in allocations(segment.excess, segment.active):
            for bonus in boosts:
                added = sum(z * (1 + x + b) for z, x, b in zip(active, arrangement, bonus, strict=True))
                outcomes[sum(weights)].add((absent, added))
    return outcomes


class Conditional(unittest.TestCase):
    def test_extrema(self):
        profiles = 0
        for a, b, m, cap in product(range(3), range(3), range(1, 4), range(1, 4)):
            for degree, e in product(range(1, m + 1), range(3 if a else 1)):
                segment = Segment(b, a, e, cap, m, degree)
                for old, possible in expand(segment).items():
                    combined = [m * absent + added for absent, added in possible]
                    self.assertEqual(segment.predict(old), (min(combined), max(combined)))
                    for absent in {pair[0] for pair in possible}:
                        active = [k for j, k in possible if j == absent]
                        self.assertEqual(segment.extended(old - absent), (min(active), max(active)))
                        self.assertTrue(all(segment.compatible(old, absent, y) for y in active))
                profiles += 1
        self.assertEqual(profiles, 378)

    def test_same_scalars_distinct_coefficients(self):
        profile = Profile((0, 1, 1, 0), (0, 1, 1, 0, 0, 0, 0, 0), 5, 1)
        old = (0, 1, 5, 0)
        correct = (*old, 0, 0, 0, 0)
        swapped = (0, 5, 1, 0, 0, 0, 0, 0)
        valid(profile.short, old, (5, 5))
        for terms in (correct, swapped):
            valid(profile.long, terms, (5, 5, 5))
            self.assertEqual(counted(terms, (5, 5, 5)), 150)
        self.assertTrue(contains(profile.vertices(), (30, 150)))
        expected = dict(low=150, high=150, outside=False, masks=4, violations=0)
        self.assertEqual(assessment(profile, old, correct), expected)
        self.assertEqual(assessment(profile, old, swapped), {**expected, "violations": 2})

    def test_active_interval(self):
        profile = Profile((0, 2), (0, 0, 0, 5), 5, 1)
        growth = assessment(profile, (0, 3), (0, 0, 0, 22))
        self.assertEqual(growth, dict(low=6, high=21, outside=True, masks=2, violations=1))
        segment = Segment(0, 2, 3, 5, 5, 5)
        self.assertEqual(segment.predict(9), (21, 60))

    def test_zero_tail(self):
        profile = Profile((0, 1), (0, 0, 0, 6), 0, 0)
        self.assertEqual(assessment(profile, (0, 1), (0, 0, 0, 6)),
                         dict(low=6, high=6, outside=False, masks=2, violations=0))
        for old, new in (((1, 1), (0, 0, 0, 6)), ((0,), (0, 0, 0, 6)), ((0, 1), (0, 0, 0, True))):
            with self.assertRaises(ValueError):
                assessment(profile, old, new)

    def test_interval_limits(self):
        # One owner has every q edge. An old occurrence can weigh 1 or 4,
        # but no combination of three such occurrences has weight four.
        profile = Profile((0, 3), (0, 3, 0, 0), 4, 1)
        item = assessment(profile, (0, 4), (0, 4, 0, 0))
        self.assertEqual(item["violations"], 0)
        self.assertNotIn(4, {sum(terms) for terms in product((1, 4), repeat=3)})
