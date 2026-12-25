"""Integer checks for the random priority and retention bounds in marked.md."""

from collections import Counter
from itertools import combinations_with_replacement, permutations, product
from math import comb, factorial, prod
import unittest


def _letters(width, needed, length):
    """Append one letter, tracking the number of required letters seen."""
    ways = [1] + [0] * needed
    totals = [ways[-1]]
    for _ in range(length):
        for k in reversed(range(needed + 1)):
            ways[k] *= width - needed + k
            if k:
                ways[k] += (needed + 1 - k) * ways[k - 1]
        totals.append(ways[-1])
    return totals


def _layers(width, allowed_sizes):
    """Append whole subsets, counting by total size and union size."""
    ways = {(0, 0): 1}
    for sizes in allowed_sizes:
        updated = Counter()
        for (n, u), count in ways.items():
            for k in sizes:
                for j in range(max(0, k - u), min(k, width - u) + 1):
                    updated[n + k, u + j] += count * comb(width - u, j) * comb(u, k - j)
        ways = updated
        yield ways


class Marked(unittest.TestCase):
    def bracket(self, num, den, top, bottom, case):
        """Certify 1 <= num/den <= exp(top/bottom) by an integer minorant."""
        self.assertGreater(den, 0, case)
        self.assertGreaterEqual(num, den, case)
        self.assertGreaterEqual(top, 0, case)
        self.assertGreater(bottom, 0, case)
        # (1 + x / k)^k <= exp(x). No logarithm or rounding tolerance.
        self.assertLessEqual(
            num * (16 * bottom) ** 16, den * (16 * bottom + top) ** 16, case
        )

    def test_all_incidence_sizes(self):
        seen = 0
        for b in range(1, 14):
            words = _letters(b, b, 13 * b)
            for a, layer in enumerate(_layers(b, [range(1, b + 1)] * 13), 1):
                rows = Counter()
                for (n, _), count in layer.items():
                    rows[n] += count
                for n in range(max(a, b), a * b + 1):
                    case = a, b, n
                    num = layer[n, b] * b**n
                    den = rows[n] * words[n]
                    self.bracket(num, den, 2 * (b - 1), a, case)
                    if b > 1:
                        top = (b - 1) * (2 * a * b + 4 * a + 5 * n - 8)
                        self.bracket(num, den, top, 4 * a * a * b, case)
                    if a >= b:
                        seen += 1
                        self.bracket(num, den, 1, 1, case)
        self.assertEqual(seen, 3822)

    def test_prescribed_rows(self):
        for width in range(1, 8):
            for length in range(1, 6):
                for sizes in combinations_with_replacement(range(1, width + 1), length):
                    n = sum(sizes)
                    if n < width:
                        continue
                    *_, layer = _layers(width, ([s] for s in sizes))
                    g, h = sizes[-1], n - sizes[-1]
                    words = _letters(width, width - g, h)[-1]
                    den = prod(comb(width, s) for s in sizes) * words
                    num = layer[n, width] * width**h
                    r = max(sizes[:-1], default=1)
                    self.bracket(
                        num, den, 2 * (width - g) * (r - 1), h + 1, (width, sizes)
                    )

    def test_uniform_words_after_replacement(self):
        for b in range(1, 6):
            for d in range(1, b + 1):
                words = Counter()
                for original in permutations(range(b), d):
                    for picks in product(*(range(i + 1) for i in range(d))):
                        word = tuple(original[p] for p in picks)
                        # Position i assigns b-i tickets to the new entry
                        # and one ticket to each earlier original.
                        words[word] += prod(
                            b - i for i, p in enumerate(picks) if p == i
                        )
                self.assertEqual(len(words), b**d)
                self.assertEqual(
                    set(words.values()), {factorial(b) // factorial(b - d)}
                )

    def test_two_columns(self):
        for t in range(1, 80):
            for s in range(t // 2 + 1):
                for optional in (False, True):
                    if t == 1 and not optional:
                        continue
                    weight = score = singleton = 0
                    for c in range(max(1, s), t - max(s, int(not optional)) + 1):
                        count = comb(t - 2 * s, c - s)
                        weight += count
                        # Common denominator (t+1)! for 1/(1+c).
                        score += count * (t - c) * (factorial(t + 1) // (c + 1))
                        if c == 1:
                            singleton += count * (t - c)
                    self.assertGreater(weight, 0)
                    self.assertLessEqual(score, weight * factorial(t + 1))
                    self.assertLessEqual(singleton, weight)


if __name__ == "__main__":
    unittest.main()
