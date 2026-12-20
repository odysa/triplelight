"""Round-trip bit ranges at either side of a homogeneous POS block."""

import struct
from types import SimpleNamespace
import unittest

if __package__:
    from .pos_endpoint import FIRST, HEADER, LAST, PARTIAL, PIECE, crc32c, encode, read
else:
    from pos_endpoint import FIRST, HEADER, LAST, PARTIAL, PIECE, crc32c, encode, read


class Endpoints(unittest.TestCase):
    rows = [(1, 2, i) for i in range(1, 5)]
    local = HEADER.pack(1, 2, 1, 0, 0, 2) + bytes([0xE4])

    def candidate(self, source, prefix, cut, last, hits=2):
        osp = SimpleNamespace(data=bytes(24) + source, adaptive=False)
        residual = HEADER.pack(1, 2, 3 if prefix else 1, 254 if prefix else 255, 0, 1) + bytes([2])
        trailer = PARTIAL.pack(24, cut, last, len(source), crc32c(source), hits)
        data, size = encode(osp, self.rows, self.local, residual + trailer)
        self.assertEqual(data[24], FIRST if prefix else LAST)
        self.assertEqual(read(data, 4, self.rows[-1], osp), self.rows)
        return osp, data, size

    def test_suffix_verifies_both_lanes(self):
        source = HEADER.pack(2, 3, 1, 0, 1, 0) + bytes([2])
        osp, data, size = self.candidate(source, False, 1, 1)
        self.assertEqual((size, len(data)), (1, 37))
        for invalid in (data[:-1], data + bytes(1), data[:24] + bytes([252]) + data[25:]):
            with self.assertRaises(ValueError):
                read(invalid, 4, self.rows[-1], osp)
        osp.data = osp.data[:-1] + bytes(1)
        with self.assertRaisesRegex(ValueError, "checksum"):
            read(data, 4, self.rows[-1], osp)

    def test_unaligned_prefix(self):
        source = HEADER.pack(2, 1, 1, 0, 1, 0) + bytes(31) + bytes([128])
        _, data, size = self.candidate(source, True, 254, 255)
        self.assertEqual((PIECE.unpack_from(data)[0], size), (24 + 27 + 31, 1))

    def test_noncontiguous_suffix_requires_an_exact_mask(self):
        # Subject 3 belongs to both predicates. Borrow only P=1.
        source = HEADER.pack(2, 3, 1, 0, 1, 1) + bytes([4, 2])
        osp, data, _ = self.candidate(source, False, 2, 2)
        self.assertEqual(data[36], 5)
        for mask in (0, 3, 13, 129):
            with self.assertRaisesRegex(ValueError, "selection"):
                read(data[:36] + bytes([mask]) + data[37:], 4, self.rows[-1], osp)

    def test_gap_anchor_is_rebased_and_overflow_rejected(self):
        # The first copied delta is nonzero. The donated anchor replaces it.
        osp = SimpleNamespace(data=bytes([0xF0]), adaptive=True)
        piece = PIECE.pack(0, 1, crc32c(osp.data), 1, 66, 254, 0)
        data = piece + struct.pack("<BBBBQ", FIRST, 0, 1, 2, 3) + bytes([2])
        self.assertEqual(read(data, 4, self.rows[-1], osp), self.rows)
        with self.assertRaisesRegex(ValueError, "overflow"):
            read(data[:8] + bytes([255] * 8) + data[16:], 4, self.rows[-1], osp)
