"""Cross-checks for the untrusted-data-independent prefix oracle."""
import random
import unittest

from .cut import FREE, Certificate, brute_force, minimum
from .exhaustive import brute, families, worst


class OracleTests(unittest.TestCase):
    def test_truth_tables_and_a_zero_instance(self):
        sets = families()
        self.assertEqual([len(sets[k]) for k in ("thresholds", "monotone")], [10, 20])
        self.assertTrue(set(sets["thresholds"]) <= set(sets["monotone"]))
        free = ((0,) * 4,) * 4
        self.assertEqual(brute(free), 0)
        self.assertEqual(worst(free), (0, 1))
        self.assertEqual(minimum({}).cost, 0)
        self.assertEqual(minimum({(0, 0): FREE}).cost, 0)

    def test_meetings_domination_and_strict_staircase(self):
        cert = Certificate.witnesses(9, 7, [(2, 3), (2, 4), (7, 1), (8, 4), (10, 8)])
        self.assertEqual(cert.points, ((0, 7), (2, 3), (7, 1), (9, 0)))
        self.assertEqual(tuple(cert.clauses()), ((2, 7), (7, 3), (9, 1)))
        self.assertEqual(minimum({(1, 1): cert}).cost, 5)
        for bad in [(), ((1, 0),), ((0, 1),), ((0, 1), (2, 1), (3, 0)), ((0, 1), (True, 0))]:
            with self.assertRaises(ValueError):
                Certificate(bad)

    def test_gaps_are_paid_in_full_and_role_ids_do_not_collide(self):
        data = {(0, 0): Certificate.witnesses(1_000_000, 1),
                (0, 1): Certificate.witnesses(1_000_001, 2)}
        optimum = minimum(data)
        self.assertEqual(optimum.forward, {0: 0})
        self.assertEqual(optimum.reverse, {0: 1, 1: 2})
        with self.assertRaises(ValueError):
            brute_force(data)
        with self.assertRaises(OverflowError):
            minimum({(1, 2): Certificate.witnesses((1 << 64) - 2, 1)})

    def test_independent_random_small_certificates(self):
        rng = random.Random(404)
        for _ in range(100):
            demands = {(i, j): Certificate.witnesses(rng.randrange(5), rng.randrange(5),
                                                      [(rng.randrange(4), rng.randrange(4))])
                       for i in range(2) for j in range(3) if rng.randrange(4)}
            self.assertEqual(minimum(demands).cost, brute_force(demands).cost)

    def test_high_multiplicity_staircase_uses_no_recursion(self):
        cert = Certificate(tuple((i, 1100 - i) for i in range(1101)))
        self.assertEqual(minimum({(0, 0): cert}).cost, 1100)
