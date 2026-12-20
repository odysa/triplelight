"""Oracle rejection tests for budgeted POS request plans."""

import unittest

if __package__:
    from .pos_cap_check import Action, audit, selected
    from .verify_frames import PIECE, REFERENCE, crc32c
else:
    from pos_cap_check import Action, audit, selected
    from verify_frames import PIECE, REFERENCE, crc32c


class Frame:
    capped = True
    guarded = False
    blocks = count = 1
    offsets = [0]
    magic = b"RDFPOS09"
    identity = "fixture"

    def __init__(self, data):
        self.data = data

    def entry(self, i):
        return (1, 2, 3, crc32c(self.data), len(self.data))


class PlanTests(unittest.TestCase):
    def test_valid_infeasible_and_suboptimal(self):
        whole = REFERENCE.pack(24, 0, 0, 27, 0, 0, 0)
        local = bytes(27)
        options = {0: [selected(local), selected(whole)]}
        self.assertEqual(audit(Frame(whole), 0, 1000, options)["optimum"], 22000)
        self.assertEqual(audit(Frame(local), 1000, 1000, options)["optimum"], 54000)
        with self.assertRaisesRegex(ValueError, "exceeded cap"):
            audit(Frame(whole), 0, 999, options)
        with self.assertRaisesRegex(ValueError, "suboptimal"):
            audit(Frame(local), 0, 1000, options)
        with self.assertRaisesRegex(ValueError, "unknown option"):
            audit(Frame(whole), 0, 1000, {0: [selected(local)]})

    def test_single_endpoint_charges_only_its_packed_span(self):
        piece = PIECE.pack(51, 1, 0, 2, 5, 0, 0)
        data = piece + bytes([251, 0, 2, 3]) + bytes(10)
        self.assertEqual(selected(data), Action("last", 38, 2, 1))
        frame = Frame(data)
        frame.guarded = True
        result = audit(frame, 0, 1000, {0: [Action("inline", 27, 0, 0), selected(data)]})
        self.assertEqual(result["last"], 1)
        self.assertEqual(result["optimum"], 27000)

    def test_merged_interval_charges_gap(self):
        left = PIECE.pack(51, 1, 0, 254, 8, 1, 0)
        right = PIECE.pack(350, 256, 0, 0, 8, 0, 0)
        plain = left + bytes([253, 0, 2]) + right
        merged = left + bytes([252, 0, 2]) + right
        self.assertEqual(selected(plain), Action("slice", 51, 256, 2))
        self.assertEqual(selected(merged), Action("merged", 51, 300, 1))
        with self.assertRaisesRegex(ValueError, "missing merged"):
            selected(left + bytes([252, 0, 1]))
