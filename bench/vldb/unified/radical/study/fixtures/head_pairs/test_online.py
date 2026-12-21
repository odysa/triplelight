from itertools import combinations_with_replacement, product
from random import Random
from unittest import TestCase

from lifetimes import Matrix
from test_lifetimes import oracle
from online import Frontier, run


def measures(f, b, x, y):
    base = Matrix.measure(f, b, [[0] * len(b) for _ in f])
    return Matrix(
        base.acquire,
        tuple(t - r for t, r in zip(base.rows, x, strict=True)),
        tuple(t - r for t, r in zip(base.cols, y, strict=True)),
    )


class TestOnline(TestCase):
    def check(self, f, b, x, y):
        table = measures(f, b, x, y)
        optimum, _ = table.optimize()
        peak, delta, order, tests = run(f, b, x, y)
        self.assertEqual(peak, table.cost(order))
        self.assertEqual(delta, max(map(max, table.acquire)))
        self.assertLessEqual(delta, optimum)
        self.assertLessEqual(peak, 2 * optimum + delta)
        for triple in tests:
            for d, r, c in triple:
                self.assertLessEqual(d + min(r, c), optimum)
                self.assertLessEqual(max(r, c), optimum + delta)
        external, atom, steps, checks = run(f, b, x, y, True)
        self.assertEqual(atom, delta)
        self.assertEqual(external, table.cost(steps))
        self.assertLessEqual(external, 2 * optimum)
        for triple in checks:
            for d, r, c in triple:
                self.assertLessEqual(d + min(r, c), optimum)
                self.assertLessEqual(max(r, c), optimum)
        return peak / optimum if optimum else 0

    def test_thresholds(self):
        count = 0
        ratio = 0
        for m, n in product(range(1, 4), repeat=2):
            for a in product(range(n + 1), repeat=m):
                for c in product(range(m + 1), repeat=n):
                    f = [[int(j >= t) for j in range(n)] for t in a]
                    b = [[int(i >= t) for i in range(m)] for t in c]
                    for k in [0, 1]:
                        x = [r[-1] * ((i + k) % 2) for i, r in enumerate(f)]
                        y = [r[-1] * ((j + k) % 2) for j, r in enumerate(b)]
                        ratio = max(ratio, self.check(f, b, x, y))
                        count += 1
        print("threshold", count, ratio)

    def test_variable_clocks(self):
        gen = Random(17029093)
        ratio = 0
        for _ in range(3000):
            m, n = gen.randrange(1, 10), gen.randrange(1, 10)
            f = [sorted(gen.randrange(500) for _ in range(n)) for _ in range(m)]
            b = [sorted(gen.randrange(500) for _ in range(m)) for _ in range(n)]
            x = [gen.randrange(r[-1] + 1) for r in f]
            y = [gen.randrange(r[-1] + 1) for r in b]
            ratio = max(ratio, self.check(f, b, x, y))
        print("variable", 3000, ratio)

    def test_all_two_by_two_with_retention(self):
        choices = [
            (list(r), k)
            for r in combinations_with_replacement(range(3), 2)
            for k in range(r[-1] + 1)
        ]
        count = 0
        for cells in product(choices, repeat=4):
            (f, x), (b, y) = [list(zip(*p)) for p in (cells[:2], cells[2:])]
            self.check(f, b, x, y)
            count += 1
        self.assertEqual(count, 38416)

    def test_all_binary_three_by_three_with_retention(self):
        choices = [
            (list(r), k)
            for r in combinations_with_replacement(range(2), 3)
            for k in range(r[-1] + 1)
        ]
        count = 0
        for cells in product(choices, repeat=6):
            (f, x), (b, y) = [list(zip(*p)) for p in (cells[:3], cells[3:])]
            self.check(f, b, x, y)
            count += 1
        self.assertEqual(count, 117649)

    def test_rule_is_tight_even_when_an_increment_is_small(self):
        for ell in (1, 2, 3, 5, 8, 16, 32, 64):
            n = ell + 2
            for delta in (1, 10, 139):
                f = [[0] * n for _ in range(n)]
                b = [[min(i, ell) * delta for i in range(n)]] + [
                    [delta] * n for _ in range(n - 1)
                ]
                table = measures(f, b, [0] * n, [0] * n)
                optimum, _ = table.optimize()
                peak, step, order, _ = run(f, b, [0] * n, [0] * n)
                self.assertEqual(optimum, ell * delta)
                self.assertEqual(step, delta)
                self.assertEqual(peak, 2 * optimum + delta)
                self.assertEqual(peak, table.cost(order))

    def test_external_attains_two_and_scratch_needs_an_additive_allowance(self):
        f = [[0, 0], [0, 0]]
        b = [[0, 1], [1, 1]]
        peak, _, _, _ = run(f, b, [0, 0], [0, 0], True)
        self.assertEqual(peak, 2)
        for ell in (2, 3, 7):
            n = ell + 2
            f = [[0] * n for _ in range(n)]
            b = [[min(i, ell) for i in range(n)]] + [[1] * n for _ in range(n - 1)]
            table = measures(f, b, [0] * n, [0] * n)
            scratch = [[0] * n for _ in range(n)]
            scratch[0][-1] = ell - 1
            _, _, order, _ = run(f, b, [0] * n, [0] * n)
            self.assertEqual(table.cost(order, scratch), 3 * ell)
            cols = "C" * (n - 1) + "R" * (n - 1)
            self.assertEqual(table.cost(table.expand(cols), scratch), ell)

    def test_no_deterministic_unknown_rule_can_beat_two(self):
        for row_first in [True, False]:
            a = [[0, 0], [0, 0]]
            b = [[0, 1], [1, 1]]
            if not row_first:
                a, b = b, a
            table = measures(a, b, [0, 0], [0, 0])
            self.assertEqual(table.acquire[0][0], 0)
            self.assertEqual(table.optimize()[0], 1)
            self.assertEqual(table.sweeps()[int(not row_first)], 2)

    def test_interior_scratch_cannot_be_paid_by_zero_residuals(self):
        n = 3
        f = [[1] * n for _ in range(n)]
        g = [[0] * n for _ in range(n)]
        g[1][1] = 100
        cost, _, _, _ = oracle(f, f, [[0] * n for _ in range(n)], g)
        self.assertGreaterEqual(cost, 100)
        peak, delta, order, _ = run(f, f, [0] * n, [0] * n)
        actual = measures(f, f, [0] * n, [0] * n).cost(order, g)
        self.assertGreater(actual, peak + delta)
        self.assertLessEqual(actual, peak + 100)

    def test_external_with_center_scratch_approaches_three(self):
        for n in (3, 4, 5, 8, 16, 32):
            f = [[int(i >= 2)] * n for i in range(n)]
            table = measures(f, f, [0] * n, [0] * n)
            extra = [[0] * n for _ in range(n)]
            extra[1][1] = n - 1
            _, _, order, _ = run(f, f, [0] * n, [0] * n, True)
            self.assertEqual(table.cost(order, extra), 3 * n - 5)
            witness = [(i, j) for i in range(2) for j in range(2)]
            witness.extend(
                (i, j) for i in range(n) for j in range(n) if i >= 2 or j >= 2
            )
            self.assertEqual(table.cost(witness, extra), n - 1)

    def test_invalid(self):
        frontier = Frontier(3, 3)
        with self.assertRaises(ValueError):
            frontier.serve(1, 1, 4, 3)
        frontier.serve(0, 0, 4, 3)
        with self.assertRaises(ValueError):
            frontier.serve(0, 1, 2, 2)
