"""Enumerate identities and clocks without using either optimizer."""
from itertools import combinations_with_replacement, product
from unittest import TestCase

import corpus_attribution as fit


def signature(clocks):
    n = len(clocks)
    return tuple(sorted(clocks)[(p * n - 1) // 100] for p in (50, 95, 99))


class Attribution(TestCase):
    def test_all_small_nearest_rank_assignments(self):
        for n in range(5):
            for old in combinations_with_replacement(range(3), n):
                for m in range(3):
                    if not n + m:
                        continue
                    # Positions 0..n are identified outside cases. The
                    # remaining labelled cases have unconstrained latency.
                    opt = {}
                    for new in product(range(3), repeat=n + m):
                        previous = opt.setdefault(signature(new), [n, n * 2])
                        a = sum(x != y for x, y in zip(old, new))
                        b = sum(abs(x - y) for x, y in zip(old, new))
                        previous[0] = min(previous[0], a)
                        previous[1] = min(previous[1], b)
                    for observed in combinations_with_replacement(range(3), n + m):
                        a, b = opt[signature(observed)]
                        self.assertEqual(
                            fit.changes(old, observed),
                            dict(min_changed=a, min_displacement_ns=b),
                            (old, observed),
                        )

    def test_every_completion_count(self):
        outside = [3, 4, 8, 10]
        signatures = [
            signature(outside + list(values))
            for n in range(6)
            for values in product([0, 4, 12], repeat=n)
        ]
        self.assertEqual(
            tuple(fit.floor(outside, 5).values()),
            tuple(map(min, zip(*signatures))),
        )

    def test_nonsorted_identity_can_change_just_one_value(self):
        # Preserving 1, 2 and 3 requires moving the old 0 to the end.
        self.assertEqual(fit.changes([0, 1, 2, 3], [1, 2, 3, 4])["min_changed"], 1)

    def test_three_distinct_ranks_and_duplicate_values(self):
        source = [2] * 100
        costs = fit.changes(source, [1] * 50 + [2] * 48 + [7] * 2)
        self.assertEqual(costs, dict(min_changed=52, min_displacement_ns=60))

    def test_cannot_discard_outside_failures(self):
        left = {"x": [1, None], "y": [10, 7]}
        right = {"x": [3, 2], "y": [4, None]}
        with self.assertRaises(ValueError):
            fit.compare(left, right, {"x"}, 1)
        self.assertEqual(fit.compare(left, right, {"x"}, 0)["outside"], 1)
