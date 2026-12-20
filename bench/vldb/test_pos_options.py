"""Independent checks for coalesced request accounting and cap recovery."""

import struct
import unittest

if __package__:
    from .pos_options import subject_cost
    from .pos_pareto import Action, allocations, price_grid
else:
    from pos_options import subject_cost
    from pos_pareto import Action, allocations, price_grid


def piece(offset, width):
    return struct.pack("<QQIBBBB", offset, 1, 0, 127, width, 0, 0)


class OptionTests(unittest.TestCase):
    def test_subject_requests_exclude_empty_pieces(self):
        for left, right, expected in [
            (0, 0, (0, 0, 0, 0)),
            (0, 8, (128, 1, 128, 1)),
            (8, 0, (128, 1, 128, 1)),
            (8, 8, (256, 2, 288, 1)),
        ]:
            data = piece(100, left) + bytes([253, 0, 2]) + piece(260, right)
            self.assertEqual(subject_cost(data), expected)

    def test_scalar_price_and_cap_can_differ(self):
        menu = [Action("inline", 100, 0, 0), Action("slice", 60, 70, 2), Action("merged", 60, 79, 1)]
        _, _, cost, gaps, _ = allocations([menu], 1000)
        self.assertEqual(cost, [200000, 199000, 190000])
        self.assertEqual(gaps, [0, 8000, 0])
        for _, strategy, _, _, _, calls, *_ in price_grid([menu], 1000):
            if strategy == "joint":
                self.assertNotEqual(calls, 1)
