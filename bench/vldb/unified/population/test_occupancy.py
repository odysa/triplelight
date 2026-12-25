"""Small exact counts, independent coefficient identities and hostile tilts."""

import itertools
import math
import unittest
from decimal import Context, Decimal
from unittest.mock import patch

if __package__:
    from . import log_count as ln
    from . import occupancy as model
else:
    import log_count as ln
    import occupancy as model


def cover_rows(a, b, n, free=0):
    return sum(
        (-1) ** k * math.comb(a, k) * math.comb((a - k + free) * b, n)
        for k in range(a + 1)
    )


def both(a, b, n):
    return sum(
        (-1) ** k * math.comb(a, k) * cover_rows(b, a - k, n) for k in range(a + 1)
    )


class Counts(unittest.TestCase):
    def includes(self, bounds, exact):
        self.assertGreater(exact, 0)
        context = Context(prec=150)
        scaled = context.multiply(context.ln(Decimal(exact)), Decimal(ln.SCALE))
        self.assertLessEqual(bounds.lo, scaled)
        self.assertGreaterEqual(bounds.hi, scaled)

    def test_complete_profiles_from_all_two_predicate_relations(self):
        profile = {}
        for mask in range(1 << 12):
            rows = [set(), set()]
            for i in range(12):
                if mask & (1 << i):
                    rows[i // 6].add((i % 2, i % 6 // 2))
            if not all(rows):
                continue
            if len({s for side in rows for s, _ in side}) != 2:
                continue
            if len({o for side in rows for _, o in side}) != 3:
                continue
            fields = tuple(
                (len(side), len({s for s, _ in side}), len({o for _, o in side}))
                for side in rows
            )
            profile[fields] = profile.get(fields, 0) + 1
        self.assertGreater(len(profile), 25)
        for shapes, count in profile.items():
            report = model.estimate(2, 3, shapes)
            lo, hi = report["joint_bits"]
            self.assertLessEqual(1 << lo, count)
            self.assertGreaterEqual(1 << hi, count)
            self.assertEqual(report, model.estimate(2, 3, shapes[::-1]))

    def test_sides_and_joint_against_inclusion_exclusion(self):
        for a, b in itertools.product(range(1, 10), repeat=2):
            for n in range(max(a, b), a * b + 1):
                self.includes(ln.occupied(a, b, n), cover_rows(a, b, n))
                self.includes(model.incidence(a, b, n), both(a, b, n))
        for a, b, n in [
            (30, 15, 100),
            (29, 31, 894),
            (9, 200, 222),
            (15, 1_000_000, 407),
        ]:
            if b > 200:
                self.includes(ln.occupied(a, b, n), cover_rows(a, b, n))
            else:
                self.includes(model.incidence(a, b, n), both(a, b, n))

    def test_prescribed_role_coverage(self):
        for u in range(1, 8):
            for sizes in itertools.combinations_with_replacement(range(1, u + 1), 4):
                if sum(sizes) < u:
                    continue
                exact = sum(
                    (-1) ** j
                    * math.comb(u, j)
                    * math.prod(math.comb(u - j, k) for k in sizes)
                    for j in range(u + 1)
                )
                self.includes(model.supports(u, sizes), exact)
        for n, a, free in [
            (129, 111, 1),
            (400, 190, 0),
            (900, 70, 413),
            (140, 3, 2**24),
        ]:
            exact = sum(
                (-1) ** j * math.comb(a, j) * (a + free - j) ** n for j in range(a + 1)
            )
            self.includes(ln.onto(n, a, free), exact)

    def test_bad_bisection_guesses_are_not_assumptions(self):
        for tiny in [1, 17, ln.SCALE - 123, ln.SCALE - 1]:
            with patch.object(ln, "_tilt", return_value=tiny):
                ln.occupied.cache_clear()
                bound = ln.occupied(7, 8, 24, 10)
                self.includes(bound, cover_rows(7, 8, 24, 10))
        ln.occupied.cache_clear()

    def test_factorial_and_multiplication_bounds(self):
        for n in [0, 1, 127, 255, 256, 257, 4096, 12003]:
            self.includes(ln.factorial(n), math.factorial(n))
        for n, k in [(10**10, 400), (10**19, 8), (10**11, 1111)]:
            self.includes(ln.choose(n, k), math.comb(n, k))

    def test_capacity_without_the_extension_bound(self):
        # Enumerate how many of the next choices fall on unseen labels.
        for u, sizes in [
            (3, [1, 1, 1, 1]),
            (12, [11, 11, 11]),
            (31, [22, 9, 1]),
            (50, [1, 8, 3, 26, 14, 22, 15, 4]),
            (13, [6, 12, 7] * 11),
        ]:
            ways = {0: 1}
            for k in sizes:
                updated = {}
                for d, w in ways.items():
                    for j in range(max(0, k - d), min(k, u - d) + 1):
                        count = math.comb(u - d, j) * math.comb(d, k - j)
                        updated[d + j] = updated.get(d + j, 0) + w * count
                ways = updated
            self.includes(ln.coverage_capacity(u, sizes), ways[u])
        for u, sizes in [
            (2**31 - 1, [2**31 - 2, 2]),
            (1_000_000, [999_999] * 400),
            (10**9, [10**6] * 1001),
            (10**9, [2 * 10**8] * 15),
        ]:
            cert = ln.coverage_capacity(u, sizes)
            max_gap = 2 * (ln.ln(u) - ln.ln(max(sizes))).hi
            self.assertLess(cert.hi - cert.lo, max_gap + ln.SCALE // 10**8)

    def test_two_set_atom_identity_and_ambiguous_last_set(self):
        for u, a, b in [(7, 6, 4), (2017, 1968, 51), (4096, 2345, 2345)]:
            exact = math.comb(u, a) * math.comb(a, a + b - u)
            bounds = ln.coverage_capacity(u, [a, b])
            self.includes(bounds, exact)
            self.assertLess(bounds.hi - bounds.lo, ln.SCALE // 10**12)
            self.assertEqual(bounds, ln.coverage_capacity(u, [b, a]))
        sets = [77, 38, 77, 11, 4]
        for target in (90, 180, 206):
            bounds = ln.coverage_capacity(target, sets)
            for shuffled in (sets[::-1], sorted(sets)):
                self.assertEqual(
                    bounds.bits(), ln.coverage_capacity(target, shuffled).bits()
                )

    def test_telescope_with_one_near_partition(self):
        # Many predicates, one duplicated role assignment.
        p = 8604
        cert = ln.coverage_capacity(p - 1, [1] * p)
        self.includes(cert, math.factorial(p - 1) * math.comb(p, 2))
        self.assertLess(cert.hi - cert.lo, 27 * ln.ln(2).lo)

    def test_wide_and_invalid_shapes(self):
        for n, a, b in [
            (2**32, 2**31, 2**30),
            (10**9, 10**9 - 1, 10**8),
            (2**32, 2**32, 2**32),
            (10**9, 10**9 - 1, 2),
            (10**9 - 1, 10**6, 1000),
        ]:
            bound = model.incidence(a, b, n)
            self.assertEqual(bound, model.incidence(b, a, n))
            self.assertLess(bound.hi - bound.lo, ln.SCALE * 33 // 10)
        for shape in [
            [],
            [(0, 0, 0)],
            [(1, 2, 1)],
            [(5, 2, 2)],
            [(True, 1, 1)],
            [(2**32 + 1, 2, 2)],
        ]:
            with self.assertRaises(ValueError):
                model.estimate(2, 2, shape)
        with self.assertRaises(ValueError):
            model.supports(100, [5, 20])
