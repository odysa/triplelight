from collections import Counter
import unittest

from .slot_bound import bits, known_multiplicities, powers, report, states
from .test_ordinal_dispatch import demand_orders


class StateSpace(unittest.TestCase):
    def test_exact_recurrence_for_every_subset_of_first_occurrences(self):
        for n in range(1, 9):
            classes = Counter()
            counts = Counter()
            for word in demand_orders(n):
                d = max(word)+1
                counts[tuple(word.count(i) for i in range(d))] += 1
                for mask in range(1 << (d-1)):
                    fixed = tuple((i, word.index(i)) for i in range(1, d) if mask & (1 << (i-1)))
                    classes[d, fixed] += 1
            for (d, fixed), size in classes.items():
                self.assertEqual(states(n, d, fixed), size)
                lo, hi = bits(n, d, fixed)
                self.assertLessEqual(1 << lo, size)
                self.assertGreaterEqual(1 << hi, size)
            for multiplicities, size in counts.items():
                self.assertEqual(known_multiplicities(multiplicities), size)

    def test_block_arithmetic_never_relies_on_float_logs(self):
        for base in (1, 2, 3, 255, 256, 257, 413014):
            for exponent in (0, 1, 1023, 1024, 1025, 6000):
                lo, hi = powers(base, exponent)
                self.assertLessEqual(1 << lo, base**exponent)
                self.assertGreaterEqual(1 << hi, base**exponent)
        with self.assertRaises(ValueError):
            states(8, 5, [(2, 6)])
        with self.assertRaises(ValueError):
            known_multiplicities([2, 0, 1])
        for row in report().values():
            self.assertLessEqual(row["lower_bytes"], row["upper_bytes"])
            self.assertLessEqual(row["upper_bytes"], row["suffix_bytes"])
