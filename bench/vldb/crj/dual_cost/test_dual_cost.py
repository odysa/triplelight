"""Finite checks independent of the Rust scheduler and its telemetry."""

from fractions import Fraction
from itertools import product
import unittest

from . import check_chain, verify_stream
from .chain import _observe


def _solve(cells):
    """Minimize the worst prefix ratio by DP over every feasible R count."""
    previous = {0: Fraction(0)}
    seen, bits = set(), []
    r = 0
    for f, cell in enumerate(cells, 1):
        seen.add(cell)
        scores = {i: max(Fraction(i, len(seen)), Fraction(f, i)) for i in range(1, f + 1)}
        current = {}
        for i, score in scores.items():
            before = min(previous[j] for j in (i - 1, i) if j in previous)
            current[i] = max(before, score)
        previous = current
        # Construct a candidate without using the product test.
        want = min(scores, key=scores.get)
        bits.append(r < want)
        r += bits[-1]
    return bits, min(previous.values())


class StreamTests(unittest.TestCase):
    def test_all_nine_step_freshness_patterns(self):
        for rest in product((False, True), repeat=8):
            cells = []
            for fresh in (True, *rest):
                cells.append((len(cells), None) if fresh else cells[-1])
            bits, optimum = _solve(cells)
            self.assertEqual(verify_stream(cells, bits).peak, optimum)

    def test_lag_on_a_reachable_fifo_prefix(self):
        roots = range(1, 6)
        edges = [(x, 500) for x in roots] + [(500, v) for v in range(600, 609)]
        edges.extend((x, 900) for x in [500, *range(10, 50)])
        _, selected, reverse = _observe(edges, roots, 900)
        cells = [key for word in selected for key, _ in word]
        bits, optimum = _solve(cells)
        result = verify_stream(cells, bits)
        self.assertTrue(all(word[-1][1] == 900 for word in selected))
        arrivals = {v for _, v in reverse[:result.opposite]}
        self.assertTrue(arrivals.isdisjoint(roots))
        self.assertTrue(arrivals.isdisjoint(v for word in selected for _, v in word))
        self.assertEqual(result.first_lag, (49, 19, 30, 31))
        self.assertEqual(result.peak, optimum)
        self.assertEqual(result[:4], (60, 20, 35, Fraction(7, 4)))

    def test_exact_tie_buys_nothing(self):
        cells = [(1, None), (1, 7), (7, None), (2, None), (2, 7), (7, None)]
        self.assertEqual(verify_stream(cells, [True] * 5 + [False]).opposite, 5)
        with self.assertRaises(ValueError):
            verify_stream(cells, [True] * 6)

    def test_empty_and_maximum_predecessor(self):
        self.assertEqual(verify_stream([], []), (0, 0, 0, None, None))
        cells = [(0, None), (0, 2**64 - 1)]
        self.assertEqual(verify_stream(cells, [True, True]).distinct, 2)

    def test_reject_untrusted_coordinates_or_step_bits(self):
        for cell in ((False, None), (0, True), (0, -1), (2**64, None), (0,), (0, 1, 2)):
            with self.assertRaises(ValueError):
                verify_stream([cell], [True])
        for bad in ([False], [1], [1.0], [], [True, False]):
            with self.assertRaises(ValueError):
                verify_stream([(0, None)], bad)


class ChainTests(unittest.TestCase):
    def test_every_cut_and_transcript(self):
        self.assertEqual(check_chain(4, 5, 16, 2), (86, 4, 132))
        self.assertEqual(check_chain(1, 1, 8, Fraction(1, 2)), (10, 2, 65))

    def test_invalid_or_too_short_witness(self):
        for args in ((False, 5, 16, 2), (1, 0, 8, 1), (1, 2, 2, 1),
                     (4, 5, 12, 2), (1, 1, 8, 0), (1, 1, 8, 0.5),
                     (1, 1, 8, Fraction(9, 7))):
            with self.assertRaises(ValueError):
                check_chain(*args)
