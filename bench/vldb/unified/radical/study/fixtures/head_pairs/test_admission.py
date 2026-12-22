"""Analytical preflight checks. No measured data access beyond receipts."""

from unittest import TestCase

import admission


class TestAdmission(TestCase):
    def test_all_vector_boundaries(self):
        for width in (1, 8, 16, 24, 64, 128, 512):
            used = capacity = 0
            for n in range(65538):
                if n > capacity:
                    capacity = max(2, capacity * 2)
                    used += capacity * width + 64
                self.assertEqual(used, admission.growth(n, width))

    def test_page_and_directory_boundaries(self):
        retained, queue, header = 0, 0, 0
        for n in range(65538):
            if n % 256 == 1:
                block = (n - 1) // 256
                if block == header:
                    header = max(2, header * 2)
                    retained += header * 8 + 64
                    queue += header * 8 + 64
                retained += 3072 + 64
                queue += 2048 + 64
            self.assertEqual(queue, admission.discovery(n, False))
            self.assertEqual(queue + retained, admission.discovery(n, True))
        used = 0
        for n in range(65538):
            if n % 128 == 1:
                used += 128 * 8 + 64
            if n % 16384 == 1:
                used += 24 + 128 * 24 + 64
            self.assertEqual(used + (64 if n else 0), admission.positions(n))

    def test_unsupported_and_extremal_metadata(self):
        a = admission.Axis(17, 16, 32)
        b = admission.Axis(17, 16, 19231)
        for h in [-1, 1 << 32]:
            with self.assertRaises(ValueError):
                admission.upper(h, a, b, "forward", True)
        for bad in [admission.Axis(1, 2, 3), admission.Axis(1, 1, -1)]:
            with self.assertRaises(ValueError):
                admission.upper(1, bad, b, "reverse", True)
        with self.assertRaises(ValueError):
            admission.upper(1, a, b, "funded", True)
        self.assertEqual(admission.upper(530219, a, b, "reverse", True), 254922720)
        self.assertLess(admission.upper(530219, a, b, "forward", True), 256 << 20)
        self.assertGreater(admission.upper(530219, a, b, "paired", False), 256 << 20)
