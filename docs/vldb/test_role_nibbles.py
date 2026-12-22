"""Independent unlimited-precision bounds and the conditional word accounting."""

from random import Random
from unittest import TestCase

from . import role_nibbles_profile as forecast


class Precision(TestCase):
    def test_domains(self):
        rng = Random(296)
        limit = (1 << 64) - 1
        for s in range(59):
            base = 1 << s
            span = 125 if not s else 126 * (base >> 1)
            for lo in (0, min(limit - span, base + 1), limit - span):
                origin = max(0, lo - base)

                def code(value):
                    return min(4095, 32 * max(0, value - origin) // base)

                self.assertLessEqual(code(lo) >> 4, 2)
                self.assertLessEqual(code(lo + span) >> 4, 253)
                for x in (0, 1, lo, lo + span, limit, origin, *[rng.getrandbits(64) for _ in range(66)]):
                    self.assertEqual(code(x) >> 5, min(127, max(0, x - origin) // base))
                    if x < origin:
                        self.assertLess(code(x) >> 4, code(lo) >> 4)
                    for k in (lo, lo + span, max(lo, min(lo + span, x + 1))):
                        if code(x) >> 4 == code(k) >> 4 and s <= 1:
                            self.assertEqual(x, k)
                        if code(x) == code(k):
                            self.assertLess(abs(k - x), max(1, base // 32))

    def test_rejections(self):
        # A matching boundary hit, high three-bit subdivision and no second load.
        event = 4 | 2 << 6 | 5 << 8 | 4 << 11 | 4 << 14 | 1 << 19

        def bill(code):
            return forecast.measure(f"{code} 0 0 0 0 0 0 3")

        result = bill(event)
        self.assertEqual(result["byte_tests"], 0)
        self.assertEqual(result["precision_retained_scalar"], 3)
        for broken in (event | 1 << 17, event | 1 << 3, event ^ 1 << 14, event + (59 << 19)):
            with self.assertRaises(ValueError):
                bill(broken)

    def test_split_cost(self):
        # Single high-byte candidate. Two physical halves carry other equal
        # bytes. The nibble proves that this unmatched ID is impossible.
        match = 3 | 3 << 6 | 6 << 8 | 3 << 11 | 2 << 14 | 2 << 17 | 20 << 19
        costs = forecast.measure(f"{match} 0 0 0 0 0 0 7")
        self.assertEqual(costs["precision_tests"], 0)
        self.assertEqual(costs["byte_tests"], 7)
        self.assertEqual(costs["extra_bytes"], 56)
        self.assertEqual(costs["shift_bytes"], 28)
