"""A multiplicative upper comparison to the same product of binomial masses."""

from fractions import Fraction
from itertools import combinations_with_replacement
from math import comb, prod
import unittest

if __package__:
    from .test_atoms import _binomial, _capacity, _cover
else:
    from test_atoms import _binomial, _capacity, _cover


class Telescoping(unittest.TestCase):
    def test_coverage(self):
        for u in range(2, 10):
            for p in range(2, 7):
                for sizes in combinations_with_replacement(range(1, u), p):
                    slack, k = sum(sizes) - u, sizes[-1]
                    if slack <= 0:
                        continue
                    num, high, _ = _capacity(u, sizes, 40)
                    pairs = [(i, u - i) for i in sizes[:-1]] + [(min(k, slack), u - k)]
                    success, total = zip(*(_binomial(r, s) for r, s in pairs))
                    self.assertLessEqual(
                        k * k * _cover(u, sizes) * high * prod(total),
                        num * u * u * prod(success),
                        (u, sizes),
                    )

    def test_conditional_binomial_atoms(self):
        for n in range(2, 25):
            for r in range(1, n):
                atom, den = _binomial(r, n - r)
                for m in range(r, n + 1):
                    # Rational q in [r/n, 1). Each subcase has m open gates.
                    for h in range(r, n):
                        price = comb(m, r) * h**r * (n - h) ** (m - r)
                        self.assertLessEqual(
                            price * (n - h) * den, atom * (n - r) * n**m, (n, m, r, h)
                        )

    def test_factorial_difference(self):
        def b(n):
            return Fraction(1, 12 * n) - Fraction(1, 360 * n**3)

        def c(n):
            return Fraction(1, 1260 * n**5)

        for j in [*range(1, 512), 10**6, 2**32, 2**64]:
            z = Fraction(1, (2 * j + 1) ** 2)
            terms = sum(z**h / (2 * h + 1) for h in range(1, 5))
            tail = z**5 / (11 * (1 - z))
            delta = b(j) - b(j + 1)
            self.assertLessEqual(delta, terms)
            self.assertLessEqual(terms + tail, delta + c(j) - c(j + 1))


if __name__ == "__main__":
    unittest.main()
