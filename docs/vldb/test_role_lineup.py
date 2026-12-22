"""Cross-check ordinal setup using actual byte movement and typed keys."""

from itertools import permutations
import json
import unittest

from . import role_lineup as lineup


def insert(order):
    physical = bytearray()
    comparisons = moves = 0
    for i, x in enumerate(order):
        lo, hi = 0, i
        while lo < hi:
            pivot = (lo+hi)//2
            comparisons += 1
            if x < order[physical[pivot]]:
                hi = pivot
            else:
                lo = pivot+1
        physical.append(i)
        for j in range(i, lo, -1):
            physical[j] = physical[j-1]
            moves += 1
        physical[lo] = i
        moves += 1
    inverse = bytearray(len(order))
    for i, j in enumerate(physical):
        inverse[j] = i
        moves += 1
    return list(inverse), comparisons, moves


class Ordinals(unittest.TestCase):
    def test_all_small(self):
        for n in range(9):
            for order in permutations(range(n)):
                prices = lineup.prices(order)
                self.assertEqual(insert(order),
                                 (list(order), prices["comparisons"], prices["moves"]))

    def test_width_extremes(self):
        for order, exact, moves in ((range(128), 649, 256), (range(127, -1, -1), 769, 8384)):
            self.assertEqual(insert(order), (list(order), exact, moves))
            costs = lineup.prices(order)
            self.assertEqual((costs["comparisons"], costs["moves"]), (exact, moves))

    def test_empty_admission(self):
        shape = {("Group", 0): (1, []), ("Group", 1): (128, list(range(128)))}
        self.assertFalse(lineup.setup(shape, "Cells")[0])
        shape["Group", 1] = 129, list(range(128))
        wide, costs = lineup.setup(shape, "Group")
        self.assertTrue(wide)
        self.assertEqual(sum(costs.values()), 0)

    def test_invalid_maps(self):
        lines = ["Raw 0 0", "Raw 1 1 0", "Group 0 1", "Group 1 2 0 1"]
        self.assertEqual(lineup.decode(lines)["Group", 1], (2, [0, 1]))
        for replacement in ("Group 1 2 0 0", "Group 1 2 1", "Group 1 4 0 1", "Group 0 0"):
            with self.assertRaises(ValueError):
                lineup.decode(lines[:-1]+[replacement])

    def test_frozen_inputs(self):
        totals = lineup.verify(json.loads(lineup.PACKET.read_bytes()))
        for family, expected in (
                ("panels", (1248, 0, 560, 93376, 97584, 2732456578, 732348112, 779146366, 677630)),
                ("extras", (960, 16, 80, 125568, 54264, 9839088, 6281652, 8470406, 176))):
            fields = ("n", "wide", "reordered", "comparisons", "moves",
                      "dynamic", "finger", "rejected", "repeat")
            self.assertEqual(tuple(totals[family][k] for k in fields), expected)
