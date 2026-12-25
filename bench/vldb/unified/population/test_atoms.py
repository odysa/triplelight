"""Exact integer controls for the whole-alphabet coefficient estimates."""

from itertools import combinations_with_replacement
from math import comb, prod
import unittest


def _cover(u, sizes):
    """Exclude sets of missed labels, independently of the tilt argument."""
    return sum(
        (-1) ** t * comb(u, t) * prod(comb(u - t, k) for k in sizes)
        for t in range(u + 1)
    )


def _capacity(u, sizes, bits=64):
    """Rational bounds on exp(L) from a bracket on the positive root."""
    p, slack = len(sizes), sum(sizes) - u
    if p == 2:
        # The sharper binomial inequality is exact in this case.
        q = prod(sizes)
        lo = hi = u * slack
    else:
        q = 1 << bits
        lo, hi = 0, q
        while hi - lo > 1:
            mid = (lo + hi) // 2
            missed = prod(u * q - mid * k for k in sizes)
            if missed * q <= (q - mid) * (u * q) ** p:
                lo = mid
            else:
                hi = mid

    # At the root D, exp(L) = U^(pU) D^(-slack) /
    # product_i[k_i^k_i (U - k_i D)^(U - k_i)].
    def denominator(d, other):
        return d**slack * prod(k**k * (u * q - other * k) ** (u - k) for k in sizes)

    return u ** (p * u) * q ** ((p - 1) * u), denominator(hi, lo), denominator(lo, hi)


def _binomial(r, s):
    return comb(r + s, r) * r**r * s**s, (r + s) ** (r + s)


class Atoms(unittest.TestCase):
    def check_shape(self, u, sizes):
        case = u, sizes
        p, k, slack = len(sizes), sizes[-1], sum(sizes) - u
        num, high, low = _capacity(u, sizes, 256 if u > 11 else 64)
        self.assertGreater(low, 0, case)
        self.assertGreaterEqual(high, low, case)
        exact = _cover(u, sizes)
        pairs = [(j, u - j) for j in sizes[:-1]] + [(min(k, slack), u - k)]
        v, w = prod(r * s for r, s in pairs), prod(r + s for r, s in pairs)
        success, total = zip(*(_binomial(r, s) for r, s in pairs))
        # Check the two lower endpoints against even the upper
        # enclosure on exp(L), removing any numerical ambiguity.
        self.assertGreaterEqual((exact * low) ** 2 * 8**p * v, num * num * w, case)
        self.assertGreaterEqual(exact * low * prod(total), num * prod(success), case)
        if p == 2:
            self.assertEqual(exact * low * prod(total), num * prod(success), case)
        # Strengthen the upper endpoint by using 87/32 > e and
        # the lower enclosure on exp(L). All checks use integers.
        self.assertLessEqual(
            (exact * high * k) ** 2 * 87**p * v,
            (num * u) ** 2 * 16**p * w,
            case,
        )

    def test_all_small_sizes(self):
        cases = 0
        for u in range(2, 12):
            for p in range(2, 6):
                for sizes in combinations_with_replacement(range(1, u), p):
                    if sum(sizes) > u:
                        self.check_shape(u, sizes)
                        cases += 1
        self.assertEqual(cases, 7498)

    def test_extreme_sizes(self):
        for u, sizes in [
            (13, [1] * 14),
            (21, [10, 2, 1, 17, 20]),
            (23, [22, 22]),
            (59, [1, 1, 58]),
            (64, [63] * 16),
            (100, [2, 11, 7, 5, 27, 49]),
            (101, [1, 101 - 1, 101 - 1]),
            (107, [3] * 36),
        ]:
            self.check_shape(u, sizes)

    def test_coarse_capacity_can_be_inconclusive(self):
        # Two observed failures of the 32-bit *test certificate*. Preserve
        # both as controls, and recheck them above with a tighter root.
        for u, sizes in [(11, [10] * 5), (64, [63] * 16)]:
            num, high, low = _capacity(u, sizes, 32)
            exact = _cover(u, sizes)
            success, total = zip(*(_binomial(k, u - k) for k in sizes))
            self.assertLess(exact * low * prod(total), num * prod(success))
            self.assertGreaterEqual(exact * high * prod(total), num * prod(success))

    def test_scaled_binomial_maxima(self):
        # The maximum over all q occurs at q = 2r/(2m+1).
        # Verify the stronger constant 87/32 > e on this finite grid.
        for m in range(1, 129):
            for r in range(1, m + 1):
                t = 2 * m + 1
                lhs = (
                    87
                    * r
                    * comb(m, r) ** 2
                    * (2 * r) ** (2 * r)
                    * (t - 2 * r) ** (t - 2 * r)
                )
                self.assertLessEqual(lhs, 16 * t**t, (m, r))

    def test_lower_binomial_constant(self):
        for r in range(1, 81):
            for s in range(1, 81):
                a, b = _binomial(r, s)
                self.assertGreaterEqual(8 * r * s * a * a, (r + s) * b * b, (r, s))
                self.assertEqual(8 * r * s * a * a == (r + s) * b * b, r == s == 1)


if __name__ == "__main__":
    unittest.main()
