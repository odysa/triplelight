"""Independent finite tests for lazy cancellation of packed rank classes."""
import unittest

from .fold import Masks, PLANS
from .fold_checks import exhaustive, grid, random_replay, suffix


class FoldedMasks(unittest.TestCase):
    def test_nonempty_suffix_does_not_certify_prefix(self):
        for policy in PLANS:
            memo = Masks(6, policy)
            for j in range(1, 6):
                memo.mark(j, 9)
            self.assertEqual(memo.successor(1, 9, ()), 6)
            self.assertEqual(memo.successor(0, 9, ()), 0)
            memo.validate()

    def test_two_historical_class_records_per_fact_is_tight(self):
        memo = Masks(4, "fold")
        memo.change(1, 1)
        memo.change(2, 3)
        memo.change(3, 3)
        for label in range(17):
            memo.mark(0, label)
            self.assertEqual(memo.successor(0, label, (1,)), 2)
        memo.change(0, 2)
        for label in range(17):
            self.assertEqual(memo.successor(0, label, (1, 3)), 4)
        memo.validate()
        self.assertEqual(memo.counters()["live"], 34)
        self.assertEqual(memo.counters()["bits"] - memo.counters()["cleared"], 34)
        with self.assertRaises(ValueError):
            memo.change(1, 2)

    def test_sparse_separation_by_depth(self):
        for n, p in ((32, 1), (128, 4), (128, 32)):
            for policy in PLANS:
                memo = Masks(n, policy)
                for j in range(n):
                    if j % (n // p):
                        memo.change(j, 1)
                    else:
                        memo.mark(j, 4)
                self.assertEqual(memo.successor(0, 4, (1,)), n)
                memo.validate()
                full = sum(min(p, 1 << d) for d in range(n.bit_length() - 1))
                self.assertEqual(memo.counters()["live"], dict(fold=1, cache=full, branch=p-1)[policy])

    def test_sentinel_cannot_hide_any_unmarked_high_rank(self):
        for policy in PLANS:
            memo = Masks(4, policy)
            for j, r in enumerate((32, 35, 32, 31)):
                memo.change(j, r)
            for j in (0, 2):
                memo.mark(j, 91)
            self.assertEqual(memo.successor(0, 91, (31, 32, 35)), 1)
            memo.change(1, None)
            self.assertEqual(memo.successor(0, 91, (31,)), 4)
            self.assertEqual(memo.successor(0, 91, ()), 3)
            memo.validate()

    def test_transition_exhaustion_and_partial_admission(self):
        self.assertEqual(sum(exhaustive(2, p)["states"] for p in PLANS), 677)
        for limit in (0, 3, None):
            trial = random_replay(31, 752, limit)
            for plan in trial["plans"].values():
                self.assertEqual(plan["limited"], limit is not None)

    def test_full_schedule_with_exact_price(self):
        for period in (0, 2, 8):
            run = grid(16, period)
            self.assertEqual(run["optimum"], 96)
            self.assertEqual(run["events"], 156)
        self.assertEqual(suffix(128, 0)["plans"]["branch"]["nodes"], 128 * 64)
