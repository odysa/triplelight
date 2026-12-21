"""Probe the graceful degradation boundaries independently of native logs."""
import unittest

from .mask_units import predict, sparse
from .rank_checks import _cost


class MaskPressure(unittest.TestCase):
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
