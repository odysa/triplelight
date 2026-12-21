"""Check quantile tradeoffs directly on reconstructed observations."""

from itertools import combinations_with_replacement, product
from math import ceil
import unittest

from . import quantile_joint as joint


def brute(size):
    """Try every output vector in the finite clock domain, including equal ranks."""
    def quantiles(vector):
        ordered = sorted(vector)
        return tuple(ordered[ceil(p*size/100)-1] for p in (50, 95, 99))

    examples = {}
    for output in product(range(3), repeat=size):
        examples.setdefault(quantiles(output), []).append(output)
    for paid in range(size+1):
        for outside in combinations_with_replacement(range(3), paid):
            for group in examples.values():
                points = []
                for result in group:
                    shifts = [abs(x-y) for x, y in zip(outside, result)]
                    points.append((sum(d > 0 for d in shifts), sum(shifts)))
                yield outside, group[0], (min(points), min(points, key=lambda t: t[::-1]))


class Diagnostics(unittest.TestCase):
    def test_all_small(self):
        for n in range(1, 6):
            for outside, target, prices in brute(n):
                self.assertEqual(joint.extremes(outside, target), prices)
                self.assertEqual(joint.extremes(outside[::-1], target[::-1]), prices)

    def test_necessary_tradeoff(self):
        self.assertEqual(joint.extremes([0, 0, 0, 2], [0, 1, 4, 5]), ((2, 6), (3, 5)))

    def test_all_change_budgets(self):
        observed = [0]*3+[3]*3
        self.assertEqual(joint.frontier([0, 1, 2, 3, 4, 4], observed),
                         [(2, 8), (3, 6), (4, 5)])
        self.assertEqual(joint.frontier(observed, observed), [(0, 0)])

    def test_unresolved_interior(self):
        outside, target = [3, 3, 5, 6, 8, 8], [0, 2, 2, 3, 3, 4]
        self.assertEqual(joint.extremes(outside, target), ((4, 17), (6, 15)))
        # A tie at slope one gives an endpoint. No interpolation is permitted.
        with self.assertRaisesRegex(ValueError, "unresolved interior"):
            joint.frontier(outside, target)

    def test_zero_gap(self):
        # All anchor values coincide. Ties can use any adjacent interval.
        outside = [4]*100
        self.assertEqual(joint.extremes(outside, outside), ((0, 0), (0, 0)))
        self.assertEqual(joint.extremes([1]*49+[2]*49, [2]*100), ((0, 0), (0, 0)))

    def test_prefer_small_replacements_even_at_large_scale(self):
        t = 2**100 + 1
        self.assertEqual(joint.extremes([0, 0, 0, 2*t], [0, t, 4*t, 5*t]),
                         ((2, 6*t), (3, 5*t)))

    def test_bad_assignment(self):
        # The cycle swaps both clocks for a cheaper assignment.
        costs = [(3, 1), (1, 3)]
        joint.certify(costs, (1, 1), (1, 0))
        for choice in [(0, 1), (1, 1), (0, 0), (-1, 1), (1, 3), (1,)]:
            with self.assertRaises(ValueError):
                joint.certify(costs, (1, 1), choice)
        # A direct move can improve a solution even with no negative cycle.
        with self.assertRaises(ValueError):
            joint.certify(costs[:1], (1, 1), (0,))

    def test_bad_input(self):
        for outside, target in [([], []), ([1, 2], [1]), ([0], [False]), ([-1], [0])]:
            with self.assertRaises(ValueError):
                joint.extremes(outside, target)
