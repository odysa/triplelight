"""Independent checks on sliced subject range arithmetic and threshold order."""

from collections import defaultdict
import unittest

if __package__:
    from .pos_coalescing import extent, schedule
else:
    from pos_coalescing import extent, schedule


class CoalescingTests(unittest.TestCase):
    def test_packed_ranges_touch_exactly_the_expected_bytes(self):
        for bits in range(65):
            for skip, count in [(0, 1), (0, 256), (1, 255), (7, 8), (9, 123), (255, 1)]:
                touched = {(skip * bits + bit) // 8 for bit in range(count * bits)}
                flags = [bits, bits + 128]
                if bits <= 62:
                    flags.append(65 + bits)
                for flag in flags:
                    piece = (1234, 0, 0, count - 1, flag, skip, 0)
                    self.assertEqual(extent(piece), (1234, len(touched)))

    def test_every_limit_occupies_every_position_once(self):
        limits = [0, 64, 128, 512]
        positions = defaultdict(list)
        for _, position, limit in schedule(limits):
            positions[limit].append(position)
        self.assertEqual(set(positions), set(limits))
        for observed in positions.values():
            self.assertEqual(sorted(observed), list(range(2 * len(limits))))
