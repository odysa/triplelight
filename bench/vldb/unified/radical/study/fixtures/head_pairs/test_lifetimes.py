"""Enumerate order ideals directly, using live per-clock memory."""

from functools import lru_cache
from itertools import product, permutations
import random
from unittest import TestCase

from lifetimes import Matrix, threshold


def oracle(rows, cols, keep, scratch=None):
    """Return the optimum, one witness, ideal count and number of extensions."""
    n, m = len(rows), len(cols)

    @lru_cache(None)
    def visit(front):
        if min(front) == m:
            return 0, (), 1
        best = None
        total = 0
        for i, j in enumerate(front):
            if j == m or (i and front[i - 1] <= j):
                continue
            advance = front[:i] + (j + 1,) + front[i + 1 :]
            height = [sum(int(r > k) for r in advance) for k in range(m)]
            active = sum(
                rows[r][x - 1] for r, x in enumerate(advance) if x and (x < m or r == i)
            )
            active += sum(
                cols[c][y - 1] for c, y in enumerate(height) if y and (y < n or c == j)
            )
            saved = sum(sum(keep[r][:x]) for r, x in enumerate(advance))
            extra = scratch[i][j] if scratch else 0
            future, path, count = visit(advance)
            total += count
            candidate = (max(future, active + saved + extra), ((i, j),) + path)
            if best is None or candidate < best:
                best = candidate
        return *best, total

    cost, path, count = visit((0,) * n)
    return cost, path, visit.cache_info().currsize, count


class TestLifetimes(TestCase):
    def check(self, f, b, out):
        optimum, route, space, schedules = oracle(f, b, out)
        table = Matrix.measure(f, b, out)
        estimate, word = table.optimize()
        self.assertEqual(estimate, optimum)
        self.assertEqual(table.cost(table.expand(word)), optimum)
        self.assertEqual(table.cost(route), optimum)
        return space, schedules

    def test_binary_thresholds(self):
        cases = states = orders = 0
        for n, m in product(range(1, 4), repeat=2):
            for r in product(range(m + 1), repeat=n):
                for c in product(range(n + 1), repeat=m):
                    f = [[int(j >= t) for j in range(m)] for t in r]
                    b = [[int(i >= t) for i in range(n)] for t in c]
                    out = [
                        [(r[i] + 2 * c[j] + i + j) % 3 for j in range(m)]
                        for i in range(n)
                    ]
                    a, d = self.check(f, b, out)
                    states += a
                    orders += d
                    cases += 1
        print("binary", cases, states, orders)

    def test_weighted(self):
        gen = random.Random(0x7545D5F0)

        def clock(length):
            return sorted(gen.randrange(1000) for _ in range(length))

        states = orders = 0
        for n, m in [(2, 3), (3, 4), (4, 5), (5, 5), (6, 6)]:
            for _ in range(24):
                f = [clock(m) for _ in range(n)]
                b = [clock(n) for _ in range(m)]
                out = [
                    [
                        gen.randrange(1 + int(i == n - 1 or j == m - 1) * 300)
                        for j in range(m)
                    ]
                    for i in range(n)
                ]
                a, d = self.check(f, b, out)
                states += a
                orders += d
        print("weighted", 120, states, orders)

    def test_static_limit(self):
        for n, m in [(1, 4), (2, 3), (3, 3)]:
            for x in product((1, 3, 11), repeat=n):
                for y in product((2, 5, 7), repeat=m):
                    f = [[a] * m for a in x]
                    b = [[v] * n for v in y]
                    table = Matrix.measure(f, b, [[0] * m for _ in x])
                    self.assertEqual(
                        table.optimize()[0], min(sum(x) + max(y), sum(y) + max(x))
                    )

    def test_bad_straight_sweeps(self):
        for n in (3, 4, 8, 16, 32, 64):
            k = n * n
            table = threshold(n, k)
            peak, _ = table.optimize()
            self.assertLessEqual(peak, 2 * k + 2 * n)
            self.assertEqual(table.sweeps(), (k * n + 1, k * n + 1))

    def test_scratch_breaks_strip_optimality(self):
        k = 100
        f = [[1] * 3, [1] * 3, [k] * 3]
        out = [[0] * 3 for _ in f]
        scratch = [[0] * 3, [0, 2 * k, 0], [0] * 3]
        table = Matrix.measure(f, f, out)
        best = min(
            table.cost(table.expand(p), scratch) for p in set(permutations("RRCC"))
        )
        cost, order, _, count = oracle(f, f, out, scratch)
        self.assertEqual((cost, best, count), (204, 303, 42))
        self.assertEqual(table.cost(order, scratch), cost)
        self.assertLessEqual(best, cost + 2 * k)

    def test_illegal_order_and_capacity(self):
        with self.assertRaises(ValueError):
            Matrix.measure([[1, 0]], [[1], [2]], [[1, 1]])
        case = threshold(2, 100)
        with self.assertRaises(ValueError):
            case.cost([(1, 1), (0, 1), (1, 0), (0, 0)])
        with self.assertRaises(ValueError):
            case.cost(case.expand("R"))
