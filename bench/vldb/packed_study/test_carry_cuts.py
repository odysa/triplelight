"""Check the mixture oracle against explicit phase enumeration and independent tiny cuts."""
from itertools import product
from random import Random
import unittest

from carry_cuts import Price, invoice, local, regions, solve, viable
from test_wd_carry import invoice as read, keys


def packed(counts, links, local_widths, donors):
    return [m-1 << 36 | previous << 44 | width << 23 | donor << 45
            for m, previous, width, donor in zip(counts, (0, *links), local_widths, donors,
                                                  strict=True)]


def oracle(ordered, widths, donors, cap, price):
    choices = [(0, 1) if d else (0,) for d in donors]
    best = None
    for bits in product(*choices):
        active = [22 if ref else w for w, ref in zip(widths, bits, strict=True)]
        costs = [d*ref for d, ref in zip(donors, bits, strict=True)]
        total = 0
        for shift in range(price.batch or 1):
            primary, decode, calls, adds = read(ordered, active, costs, cap, price.batch, shift)
            total += 1000*sum(active) + price.q*(primary+decode+price.c*(calls+adds))
        if best is None or total < best:
            best = total
    return best


def check(test, counts, links, widths, donors, cap, price):
    words = packed(counts, links, widths, donors)
    active, _ = regions(words, cap)
    mask = local(words, price)
    before = price.charge(invoice(words, mask, cap))
    work = solve(words, active, mask, price, cap)
    best = oracle(keys(counts, links), widths, donors, cap, price)
    test.assertEqual(price.charge(invoice(words, mask, cap)), best)
    test.assertEqual(before-work["saving"], best)
    return work


class Thresholds(unittest.TestCase):
    def test_forward_skyline(self):
        seed = Random(412)
        for _ in range(200):
            rows = [(seed.randrange(30), -seed.randrange(9), -seed.randrange(11)) for _ in range(60)]
            limit = seed.randrange(35)
            expect = []
            for row in sorted(rows):
                if row[0] < min(rows)[0]+max(1, limit):
                    if not any(x <= row[1] and y <= row[2] for _, x, y in expect):
                        expect.append(row)
            self.assertEqual(viable(rows, limit), expect)

    def test_fwd_and_reversed_limits(self):
        from unittest.mock import patch
        words = packed([1, 1], [1], [60, 46], [27, 100])
        for name in ("MAX_LABELS", "MAX_TAPE"):
            with patch("carry_cuts."+name, 0), self.assertRaisesRegex(ValueError, "limit"):
                solve(words, [(0, 2)], bytearray(2), Price(1000, 1, 1), 64)

    def test_every_tiny_coupling(self):
        for counts, links, widths in product(product((1, 2), repeat=3), product((0, 1), repeat=2),
                                              product((27, 32), repeat=3)):
            for h in (1, 2, None):
                check(self, counts, links, widths, [27]*3, 56, Price(1000, 7, h))

    def test_synthetic_prices(self):
        seed = Random(793)
        for _ in range(500):
            n, cap = seed.randint(2, 7), seed.randint(37, 130)
            counts = [seed.choice((1, 1, 1, 2, 4)) for _ in range(n)]
            links = [seed.choice((0, 1, 1)) for _ in range(n-1)]
            widths = [seed.randint(27, cap) for _ in counts]
            donors = [seed.choice((0, 27, 30, seed.randint(27, 2*cap))) for _ in counts]
            price = Price(seed.choice((0, 100, 307, 1000)), seed.choice((0, 1, 7, 23, 64)),
                          seed.choice((1, 2, 5, 7, None)))
            check(self, counts, links, widths, donors, cap, price)

    def test_adjacent_disjoint_and_shared_active(self):
        counts = [1, 2, 1, 3, 2, 1, 1]
        links = [1, 1, 0, 0, 1, 1]
        words = packed(counts, links, [33]*7, [27]*7)
        spans, stats = regions(words, 64)
        self.assertEqual(spans, [(0, 3), (4, 7)])
        self.assertEqual((stats["keys"], stats["ranks"]), (3, 6))
        for h in (1, 2, 7, None):
            check(self, counts, links, [33]*7, [27]*7, 64, Price(1000, 2, h))

    def test_half_cap_is_unnecessary(self):
        # Expanding the middle frame changes two primary calls.
        for h in (1, 2, 7, None):
            work = check(self, [1]*3, [1, 1], [29, 54, 29], [0, 65, 0], 80, Price(1000, 64, h))
            self.assertEqual(work["saving"], 63000*(h or 1))
            self.assertEqual(work["differences"], 1)

    def test_empty_and_zero_call_prices(self):
        for h in (1, 5, None):
            for q in (0, 100, 1000):
                price = Price(q, 0, h)
                work = check(self, [2, 1, 3], [1, 1], [57]*3, [31, 0, 82], 64, price)
                self.assertEqual(work["saving"], 0)
                self.assertEqual(solve([], [], bytearray(), price)["saving"], 0)

    def test_original_927_tie(self):
        words = packed([1]*927, [1]*926, [283]*927, [283]*927)
        spans, _ = regions(words)
        for h in (1, 2, 7, None):
            price = Price(1000, 239, h)
            mask = local(words, price)
            self.assertFalse(any(mask))
            work = solve(words, spans, mask, price)
            self.assertEqual(work["saving"], 239000*(h or 1))
            self.assertEqual(price.charge(invoice(words, mask)), 524921000*(h or 1))


if __name__ == "__main__":
    unittest.main()
