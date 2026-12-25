"""Exhaust small RDF interpretations of one projected mask and one extension."""

from itertools import combinations, product
from math import prod
import unittest

from .frontier import Profile, contains, hull


def allocations(total, n):
    """Ordered weak compositions, including zero parts for empty supports."""
    if n == 0:
        if total == 0:
            yield ()
        return
    for d in range(total + 1):
        for rest in allocations(total - d, n - 1):
            yield (d,) + rest


def combine(first, second):
    return {(x + a, y + b) for x, y in first for a, b in second}


def possible(k, mask, missing, active, extra, total, h):
    """Retain every attainable pair, including non-extreme degree distributions."""
    answers = set()
    for parts in allocations(total - h, h):
        # One fresh term with no outgoing edges suffices for any
        # independent initial choice. The added branch needs d distinct terms.
        weights = [n + 1 for n in parts]
        slots = [weights + [1] if mask & (1 << j) else [max(1, total)] for j in range(k)]
        starts = {prod(factors) for factors in product(*slots)}
        base = {(0, 0)}
        for _ in range(missing):
            base = combine(base, {(x, x * max(1, total)) for x in starts})
        for offsets in allocations(extra, active):
            run = base
            for n in offsets:
                terms = weights + [1] * (n + 1)
                ends = {sum(edge) for edge in combinations(terms, n + 1)}
                run = combine(run, {(x, x * y) for x, y in product(starts, ends)})
            answers |= run
    return answers


class Extreme(unittest.TestCase):
    def test_invalid_data(self):
        for args in [((), (), 0, 0), ((1,), (0, 0), 1, 1), ((1,), (1, 1), 2, 1),
                     ((1, 2), (0, 3, 1, 0), 1, 1), ((2,), (0, 1), 0, 0),
                     ((True,), (0, 1), 0, 0), ((1,), (0, 1), 2, 0), ((1,), (0, 1), 0, 1)]:
            with self.subTest(args), self.assertRaises(ValueError):
                Profile(*args)
        empty = Profile((0,), (0, 0), 3, 1)
        self.assertEqual(empty.bounds(), dict(short=[0, 0], long=[0, 0], ratio=[], vertices=[(0, 0)]))

    def test_all_unit_choices(self):
        scanned = 0
        for k, total, missing, active in product(range(4), range(5), range(2), range(3)):
            n = 1 << k
            for mask, h, extra in product(range(n), range(int(total > 0), total + 1), range(3 if active else 1)):
                short, long = [0] * n, [0] * (2 * n)
                short[mask], long[mask], long[mask + n] = missing + active, missing, active + extra
                model = Profile(tuple(short), tuple(long), total, h)
                points = possible(k, mask, missing, active, extra, total, h)
                self.assertEqual(model.vertices(), hull(points), model)
                for c, d in [(-2, 1), (3, -1), (-5, 2), (0, -1), (1, 0)]:
                    self.assertEqual(model.support(c, d), max(c * x + d * y for x, y in points))
                scanned += 1
        self.assertEqual(scanned, 2310)

    def test_joint_rejection_inside_individual_ranges(self):
        # One previous branch. The extension misses at every unit,
        # so y is always exactly three times x, even if x is unknown.
        model = Profile((0, 1), (0, 1, 0, 0), 3, 1)
        vertices = model.vertices()
        self.assertTrue(contains(vertices, (2, 6)))
        self.assertFalse(contains(vertices, (2, 7)))
        self.assertEqual(model.bounds()["ratio"], ["3", "3"])

    def test_lattice_feasibility_is_stricter(self):
        model = Profile((0, 1), (0, 1, 0, 0), 4, 1)
        self.assertTrue(contains(model.vertices(), (2, 8)))
        self.assertNotIn((2, 8), possible(1, 1, 1, 0, 0, 4, 1))
