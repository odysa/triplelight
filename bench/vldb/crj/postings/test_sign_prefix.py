import unittest
from collections import Counter

from . import sign_capture as run
from .sign_cases import CASES
from .sign_prefix import RULES, Plan, choice, enumerate_cases, predict


class SignedPrefixes(unittest.TestCase):
    def test_hidden_assignments_require_both_bounds(self):
        # With four yes rows and two unseen labels accounting for eight
        # further rows, either sign on the hidden suffix is possible.
        self.assertIsNone(choice("exact", 12, 2, 0, 4))
        self.assertTrue(choice("twice", 12, 2, 0, 4))
        self.assertIsNone(choice("guard", 12, 2, 0, 4))
        self.assertEqual(predict((4, -5, -3), "guard"), Plan(3, 8, 4, False, 4))
        # Two unread labels instead of one cover the worst-case excess of two.
        self.assertEqual(predict((4, -5, -2, -1), "guard"), Plan(2, 5, 4, False, 4))
        self.assertEqual(predict((4, -5, -3), "twice"), Plan(1, 0, 4, True, 8))
        self.assertEqual(predict((4, -5, -3), "exact"), Plan(3, 8, 4, False, 4))

    def test_ties_zero_minority_and_width_limit(self):
        self.assertEqual(predict((2, -2), "exact"), Plan(2, 2, 2, False, 2))
        self.assertEqual(predict((-2, 2), "exact"), Plan(1, 2, 0, False, 2))
        for rule in RULES:
            self.assertEqual(predict((), rule), Plan(0, 0, 0, False, 0))
            self.assertEqual(predict((1, 1, 1), rule).marks, 0)
            self.assertEqual(predict((-1, -1, -1), rule).marks, 0)
            high = 1 << 31
            self.assertEqual(predict((high, 1-high), rule), Plan(1, 0, high, True, high-1))
            with self.assertRaises(ValueError):
                predict((1, 0, -2), rule)

    def test_small_enumeration_retains_losses(self):
        stats = enumerate_cases(7)
        self.assertEqual(stats["signed_compositions"], 2186)
        self.assertGreater(stats["rules"]["twice"]["more_units"], 0)
        self.assertEqual(stats["rules"]["guard"]["more_units"], 0)

    def test_audit_is_separate_from_the_rotated_mirrors(self):
        first, *blocks = run.blocks()
        self.assertEqual(first, (0, list(run.POLICIES), list(CASES)))
        self.assertEqual(len(blocks), 2*len(run.POLICIES))
        for (_, order, keys), (_, mirrored, reverse) in zip(blocks[::2], blocks[1::2], strict=True):
            self.assertEqual(order, mirrored[::-1])
            self.assertEqual(keys, reverse[::-1])
        for arm in run.POLICIES:
            self.assertEqual(set(Counter(order.index(arm) for _, order, _ in blocks).values()), {2})
