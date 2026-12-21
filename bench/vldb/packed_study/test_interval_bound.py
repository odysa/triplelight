"""Independent exhaustive checks of the interval extension with nonlocal costs."""
from itertools import product
from random import Random
import unittest

from interval_bound import certify


def exact(lengths, demands, call, cap):
    """Enumerate every partition of each interval and price its best one."""
    total = 0
    for start, stop, weight in demands:
        best = stop - start
        for split in product((0, 1), repeat=stop-start-1):
            group, groups = lengths[start], 1
            for bit, n in zip(split, lengths[start+1:stop], strict=True):
                group = n if bit else group + n
                groups += bit
                if group > cap:
                    break
            else:
                best = min(best, groups)
        total += weight * call * best
    return total


class IntervalBound(unittest.TestCase):
    def test_overlap_and_shared_donors(self):
        rng = Random(5723)
        for _ in range(80):
            n = rng.randrange(1, 8)
            available = [rng.randint(27, 100) for _ in range(n)]
            intervals = [(start, rng.randint(start+1, n), rng.randint(1, 500))
                         for start in (rng.randrange(n) for _ in range(5))]
            options = []
            for flags in product((0, 1), repeat=n):
                lengths = [22 if yes else full for yes, full in zip(flags, available, strict=True)]
                # Nonseparable donor cost. Selected neighboring ranks
                # use overlapping donors in the same request.
                donors = 0
                primary = 0
                for a, b, q in intervals:
                    primary += q * sum(lengths[a:b])
                    needed = {j for i in range(a, b) if flags[i] for j in (i, i+1)}
                    donors += q * (38 * len(needed) + 64 * sum(j-1 not in needed for j in needed))
                score = 1000 * sum(lengths) + primary + donors
                options.append((score, lengths, donors, score + exact(lengths, intervals, 64, 130)))
            _, chosen, donor, actual = min(options)
            check = certify(chosen, intervals, 64, cap=130, donor=donor)
            optimal = min(x[-1] for x in options)
            self.assertEqual(check["upper"], actual)
            self.assertLessEqual(check["lower"], optimal)
            a, b = check["fraction"]
            self.assertLessEqual(actual * b, optimal * a)

    def test_reject_invalid_and_isolate_feasibility_gap(self):
        proof = certify([80, 80], [(0, 2, 3), (0, 1, 11)], 13, cap=100, feasible_extra=71)
        self.assertEqual(proof["peak_continuation_load"], 3)
        self.assertEqual(proof["upper"] - proof["lower"], 110)
        for demand in ((0, 0, 1), (0, 3, 7), (0, 1, -1)):
            with self.assertRaises(ValueError):
                certify([40, 50], [demand], 42)
