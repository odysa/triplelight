from bisect import bisect_left, bisect_right
from itertools import product
from random import Random
import unittest

from paired_geometry import bounds
from paired_route import Native, lower, strategies
from verify_frames import BLOCK


def direct(offsets, required, cap, call):
    """Small independent exact cover by forward contiguous calls."""
    if not required:
        return 0
    first = min(required)
    return min(offsets[end] - offsets[first] + call
               + direct(offsets, {i for i in required if i >= end}, cap, call)
               for end in range(first + 1, len(offsets)) if offsets[end] - offsets[first] <= cap)


def all_plans(axes, requests, mandatory, cap, call):
    best = None
    for roles in product((0, 1), repeat=len(requests)):
        cells = [set(), {i for a, b in mandatory for i in range(a, b)}]
        for pair, role in zip(requests, roles):
            cells[role].update(range(*pair[role]))
        total = sum(direct(axis, subset, cap, call) for axis, subset in zip(axes, cells))
        best = total if best is None else min(best, total)
    return best


class Geometry(unittest.TestCase):
    def test_boundary_frame_search(self):
        rows = sorted([(a, b, i + 1) for a, b, count in [(1, 2, 10), (1, 3, 246), (2, 4, 777), (4, 1, 1)]
                       for i in range(count)])

        class Index:
            count = len(rows)
            blocks = (count + BLOCK - 1) // BLOCK

            def entry(self, rank):
                return rows[min(len(rows), (rank + 1) * BLOCK) - 1]

        for n in (1, 2):
            for key in product(range(1, 7), repeat=n):
                touched = []

                def read(rank):
                    touched.append(rank)
                    return rows[rank * BLOCK:(rank + 1) * BLOCK]

                prefixes = [row[:n] for row in rows]
                observed = bounds(Index(), key, read)
                self.assertEqual((observed.lo, observed.hi),
                                 (bisect_left(prefixes, key), bisect_right(prefixes, key)))
                self.assertLessEqual(len(touched), 2)
                a, b = observed.span(True)
                self.assertEqual(set(range(a, b)), {i // BLOCK for i, x in enumerate(prefixes) if x == key})
                self.assertTrue(observed.first <= a <= b <= observed.stop)
        # Exact end at a full block needs the successor as an absence proof.
        self.assertEqual(bounds(Index(), (1, 3), read).span(False), (0, 2))

    def test_padding_and_caps(self):
        for lengths in product((1, 2, 4), repeat=4):
            offsets = [sum(lengths[:i]) for i in range(5)]
            role = Native(offsets, 5)
            for mask in product((0, 1), repeat=4):
                required = {i for i, bit in enumerate(mask) if bit}
                ranges = [(i, i + 1) for i in required]
                for c in (0, 1, 4, 7):
                    self.assertEqual(role.quote(ranges, c).score(c), direct(offsets, required, 5, c))
        with self.assertRaises(ValueError):
            Native([0, 6], 5).quote([(0, 1)], 4)

    def test_two_order_cut_and_bounded_enumeration(self):
        rng = Random(742)

        def interval():
            return tuple(sorted(rng.choices(range(6), k=2)))

        def offsets():
            lengths = [rng.randint(1, 4) for _ in range(5)]
            return [sum(lengths[:i]) for i in range(6)]

        for _ in range(240):
            axes = [offsets(), offsets()]
            requests = [(interval(), interval()) for _ in range(rng.randrange(5))]
            mandatory = [interval() for _ in range(rng.randrange(3))]
            call = rng.randrange(6)
            self.assertEqual(lower(axes, requests, mandatory, call),
                             all_plans(axes, requests, mandatory, 100, call))
            quoted = strategies([Native(a, 5) for a in axes], requests, mandatory, call)
            self.assertEqual(quoted["joint"].score(call), all_plans(axes, requests, mandatory, 5, call))

    def test_counterexample_for_separate_predictions(self):
        # Different object spans, with a common expensive middle frame.
        requests = [((0, 1), (0, 2)), ((1, 2), (1, 3))]
        axes = ([0, 5, 10], [0, 1, 6, 7])
        quote = strategies([Native(a) for a in axes], requests, [], 0)
        self.assertEqual(quote["grouped"].payload, 10)
        self.assertEqual(quote["joint"].payload, 7)
        self.assertEqual(lower(axes, requests, [], 0), 7)
