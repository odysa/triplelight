import unittest

from .rank_shapes import late_root, turnover
from .residual import Missing
from .shrink_checks import prices
from .shrinking import Shrinking
from .slot_checks import Grid


class Renewal(unittest.TestCase):
    def test_expired_partial_label_group(self):
        # Label 10 has latest nominal use, but that row is already direct.
        # Its remaining row expires before the last use of label 11.
        support = Missing(1, [10, 11, 10], rows=[1, 2, 3], columns=[9])
        support.hit(0, 3)
        self.assertEqual(support.step(10), ())
        self.assertEqual(support.step(11), [])
        self.assertTrue(support.active(0))
        self.assertEqual(support.step(10), [0])
        self.assertEqual(support.live, 0)
        support.validate()

    def test_pending_cycle_and_retirement(self):
        # Equality of s and t alone does not certify a positive-length path.
        s = Missing(3, [5, 5], rows=[1, 2], columns=[1, 5, 3])
        self.assertTrue(s.active(0))
        self.assertFalse(s.active(1))
        self.assertFalse(s.hit(0, 1))
        self.assertTrue(s.hit(0, 2))
        s.remove(2)
        s.step(5)
        s.step(5)
        self.assertEqual(s.live, 0)
        s.validate()

    def test_direct_and_stale_owners(self):
        for family, expected in ((late_root, (31, 31, 0, 1)), (turnover, (0, 12, 12, 0))):
            grid = Grid(family(12, 3))
            plans = [Shrinking("once"), Shrinking(direct=False), Shrinking(), Shrinking("pressure")]
            jumps = [grid.measure("deficit", width=2, renewal=plan)["rank_jumps"] for plan in plans]
            self.assertEqual(tuple(jumps), expected)

    def test_pressure_can_evict_a_future_hot_owner(self):
        # Abstract stream with initial supports (5,5,5), shrinking to (1,1,5).
        for when in ("once", "pressure"):
            index = Shrinking(when)
            labels = [10] + [11] * 13
            index.install(range(14), labels, range(100, 115), 2)
            index.start(10)
            for rank in range(1, 4):
                for j in range(5 * rank - 5, 5 * rank):
                    index.mark(j, 30 + rank)
                    index.change(j, rank)
                index.flush(rank)
            for j in (1, 2, 3, 4, 6, 7, 8, 9):
                index.mark(j, 11)
            index.start(11)
            for _ in range(5):
                if index.code(3) is None:
                    index.missed(1, 3)
            for row in range(2, 14):
                index.start(11)
                if index.code(2) is None:
                    index.missed(row, 2)
            index.validate()
            self.assertEqual(index.evidence()["jumps"], 5 if when == "once" else 13)

    def test_retained_optima(self):
        self.assertEqual(len(prices()), 18)


if __name__ == "__main__":
    unittest.main()
