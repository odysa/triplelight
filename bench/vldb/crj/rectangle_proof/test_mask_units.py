"""Probe the graceful degradation boundaries independently of native logs."""
import unittest

from .fold_checks import grid
from .mask_units import predict, sparse
from .rank_checks import _cost


class MaskPressure(unittest.TestCase):
    def test_grid_emits_numeric_counts(self):
        modes = grid(8, 2)["strategies"]
        limited = [m["mask_limited"] for m in modes.values() if "mask_limited" in m]
        self.assertTrue(limited)
        for n in limited:
            self.assertIs(type(n), int)
            self.assertEqual(n, 0)

    def test_sparse_controls(self):
        (g, a, b), opt = sparse(7)
        self.assertEqual(_cost(g, a, b), opt)
        trial, opt, count = predict(80, None, False, "cache", memo_stop=32)
        self.assertEqual((count, opt, trial["events"]), (6320, 162, 164))
        self.assertEqual((trial["mask_limited_at"], trial["mask_fills"]), (1, 32))
        plain, _, expected = predict(80, None, False, "cache", declined=True)
        self.assertEqual((plain["pairs"], plain["events"], expected), (6400, 164, count))

    def test_early_release(self):
        initial, _, count = predict(16, 2, False, "fold")
        released, _, check = predict(16, 2, False, "fold", release=1)
        self.assertEqual((released["events"], count), (initial["events"], check))
        self.assertTrue(released["rank_released"])
        self.assertGreater(released["pairs"], initial["pairs"])
