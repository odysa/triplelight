"""Exact controls for the scalar atom and variance estimates."""

from itertools import product
from math import comb
import unittest


def _weights(rows, free, width):
    counts = [1]
    for i in range(rows + free):
        new = [0] * (len(counts) + width)
        for k in range(int(i < rows), width + 1):
            ways = comb(width, k)
            for n, value in enumerate(counts):
                new[n + k] += value * ways
        counts = new
    return counts


def _interval(a, f, b, n, coeff):
    # Bound the target mass at the exact mean by bracketing p.
    q = 1 << 40
    low, high = 0, q
    while high - low > 1:
        x = (low + high) // 2
        occ = q**b - (q - x) ** b
        if b * x * (a * q**b + f * occ) <= n * q * occ:
            low = x
        else:
            high = x

    def mass(x, y):
        numerator = coeff * x**n * (q - y) ** ((a + f) * b - n)
        denominator = q ** (f * b) * (q**b - (q - y) ** b) ** a
        return numerator, denominator

    return mass(low, high), mass(high, low)


def _atom_margin(weights, t):
    weight = sum(weights)
    centered = sum((i - t) * w for i, w in enumerate(weights))
    square = sum((i - t) ** 2 * w for i, w in enumerate(weights))
    return weight**2 * (weight + 2 * abs(centered)) - weights[t] ** 2 * (
        weight + 2 * square
    )


class Scalar(unittest.TestCase):
    def test_log_concave(self):
        for length in range(1, 7):
            for masses in product(range(1, 6), repeat=length):
                if all(
                    a * c <= b * b for a, b, c in zip(masses, masses[1:], masses[2:])
                ):
                    for t in range(length):
                        self.assertGreaterEqual(_atom_margin(masses, t), 0)
        # An interval of positive probabilities alone does not suffice.
        self.assertLess(_atom_margin([1, 1, 1, 100, 1, 1, 1], 3), 0)

    def test_symmetric_geometrics(self):
        for h in range(1, 41):
            masses = [2 ** (h - abs(t - h)) for t in range(2 * h + 1)]
            margin = _atom_margin(masses, h)
            self.assertGreater(margin, 0)
            if h == 40:
                self.assertLess(margin * 10**8, sum(masses) ** 3)

    def test_scalar_variance(self):
        for a, f, b in product(range(1, 7), range(4), range(1, 9)):
            coeff = _weights(a, f, b)
            m = (a + f) * b
            for x in range(1, 10):
                masses = [w * x**i * (10 - x) ** (m - i) for i, w in enumerate(coeff)]
                w = sum(masses)
                mean = sum(i * c for i, c in enumerate(masses))
                var = w * sum(i * i * c for i, c in enumerate(masses)) - mean**2
                r, s = mean - a * w, m * w - mean
                self.assertGreaterEqual(2 * (m - a) * var, r * s)
                self.assertLessEqual(var, w * min(mean, 2 * r, s))
                for t in range(a, m + 1):
                    self.assertGreaterEqual(_atom_margin(masses, t), 0)

    def test_atoms_at_exact_mean(self):
        for a, f, b in product(range(1, 7), range(4), range(1, 9)):
            coeff = _weights(a, f, b)
            m = (a + f) * b
            for n in range(a + 1, m):
                (x, y), (u, v) = _interval(a, f, b, n, coeff[n])
                case = (a, f, b, n)
                self.assertGreater(x, 0, case)
                self.assertGreater(v, 0, case)
                self.assertLessEqual(x * v, u * y, case)
                r, s = n - a, m - n
                self.assertGreaterEqual(
                    18 * (12 * min(n, 2 * r, s) + 1) * x * x, 12 * y * y, case
                )
                self.assertLessEqual((r + s + r * s) * u * u, (r + s) * v * v, case)


if __name__ == "__main__":
    unittest.main()
