"""Sharpness of the first-key guard under independent interior deadlines."""

from itertools import combinations
from unittest import TestCase

from . import role_leaf as leaf, role_leaf_check as checks
from . import role_live_hull as live, role_probe_book as books
from .test_role_live_hull import best


def compare(mask, width, k, trace):
    """Simulate the literal moves and forced skips on one arbitrary singleton path."""
    low, high = 0, width
    for pivot in trace:
        candidates = [i for i in range(low, high) if mask >> i & 1]
        if not candidates or not low <= pivot < high:
            return False
        q = min(candidates[-1], max(candidates[0], pivot))
        if q == k:
            return pivot == k
        if q < k:
            low = q + 1
        else:
            high = q
    return True


def paths(width, k):
    """Enumerate all ancestor orders terminating with k as a singleton."""
    for left in range(1 << max(k - 1, 0)):
        lower = [i for i in range(k) if i == k - 1 or left >> i & 1]
        for right in range(1 << max(width - k - 2, 0)):
            upper = [i for i in reversed(range(k + 1, width)) if i == k + 1 or right >> (i - k - 2) & 1]
            levels = len(lower) + len(upper)
            for which in combinations(range(levels), len(lower)):
                a, b = iter(lower), iter(upper)
                yield [next(a) if i in which else next(b) for i in range(levels)] + [k]


class Leaf(TestCase):
    def test_assignment(self):
        for width in range(1, 7):
            for k in range(width):
                for trace in paths(width, k):
                    for mask in range(1 << width):
                        self.assertEqual(
                            compare(mask, width, k, trace), leaf.full_leaf(mask, 0, width, k, trace)
                        )

    def test_opaque_search(self):
        for n, m in ((11, 9), (12, 10), (15, 9)):
            caps = [a for a, _ in checks.budgets(n, m)]
            caps[1] = 1
            for v in range(1, 1 << (m - 2)):
                mask = (1 << (m - 1)) + 2 * v + 1
                self.assertEqual(leaf.forced(n, m, mask), best(mask, caps) == float("inf"))

    def test_switch_can_lose(self):
        mask = 259
        self.assertFalse(leaf.forced(11, 9, mask))
        c = live.Hull(b"")
        d = live.Hull(books.generate("dense"))
        self.assertEqual(live.validate(c, 11, 9, 13, mask).path, (0, 8, 1))
        self.assertEqual(live.validate(d, 11, 9, 13, mask).path, (6,))
        self.assertEqual(live.validate(c, 11, 9, 1, mask).path, (0,))
        self.assertEqual(len(live.validate(d, 11, 9, 1, mask).path), 2)

    def test_critical_mirror(self):
        for n, m, needed in ((11, 9, [1, 4, 5, 7]), (16, 10, [1, 3, 5, 7]), (16, 14, [1, 7, 9, 11])):
            mask = 1 + (1 << (m - 1))
            full = mask + sum(1 << i for i in needed)
            self.assertTrue(leaf.forced(n, m, full))
            for i in needed:
                self.assertFalse(leaf.forced(n, m, full ^ (1 << i)))
        self.assertFalse(leaf.forced(16, 14, sum(1 << i for i in (0, 1, 7, 10, 11, 13))))
