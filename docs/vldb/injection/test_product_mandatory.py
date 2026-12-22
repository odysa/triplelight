"""Check oracle scope, counterfactual covers, acquisition order and frozen pricing."""
from collections import Counter
from fractions import Fraction
from itertools import product
from random import Random
import unittest

from . import product_blockers as blockers, product_forecast as forecast, product_mandatory as logic
from . import product_mandatory_check as checks, product_prefix as policy, product_prefix_replay as replay


class Necessity(unittest.TestCase):
    def test_either_sign_can_remove_a_row(self):
        powers = {0: (0,), 1: (0, 1), 2: (0, 0, 1)}
        result = logic.classify(powers, {})
        self.assertFalse(result.necessary)
        self.assertEqual(set(result.omittable_zero), {1, 2})
        self.assertEqual(set(result.omittable_positive), {0, 1, 2})
        aligned = logic.classify({0: (0, 1), 1: (1, 2), 2: (2, 3)}, {})
        self.assertEqual(aligned.necessary, {1})
        self.assertEqual(set(aligned.omittable_zero), {0, 2})
        self.assertFalse(aligned.omittable_positive)

    def test_earlier_zero_cannot_be_activated(self):
        rows = {0: (0,), 1: (0, 1, 2), 2: (1,), 3: (2,), 4: (1, 2)}
        unlocked = logic.classify(rows, {})
        self.assertIn(0, unlocked.omittable_positive)
        self.assertIn(0, unlocked.omittable_zero)
        result = logic.classify(rows, {4: 0})
        self.assertIn(0, result.necessary)
        self.assertEqual(result.implied, {1})
        with self.assertRaises(ValueError):
            logic.classify(rows, {1: 1, 4: 0})
        # Integer solutions fix both factors. They are not fixed over the real domain.
        real = logic.classify({0: (0,), 1: (0, 1)}, {1: 1})
        self.assertEqual(real.necessary, {0})

    def test_path_blocker_budget(self):
        yes = [(1, 2, 1), (-1, 2, -1)]
        no = [(1, 1, 1), (-1, -1, -1)]
        self.assertTrue(checks.boolean_check(yes)["satisfiable"])
        self.assertFalse(checks.boolean_check(no)["satisfiable"])
        graph, slot = blockers.construct(no)
        with self.assertRaisesRegex(ValueError, "rank search budget"):
            logic.classify(graph.rows, graph.prior, cap=1)
        data = blockers.assignment(graph, None)
        variants = data.copy()
        start = graph.rows[slot][0]
        variants[start] = 1
        for k, v in graph.prior.items():
            if v and start in graph.rows[k]:
                other, = set(graph.rows[k]) - {start}
                variants[other] = 4
        a, b = (checks.amounts(graph.rows, values) for values in (data, variants))
        self.assertEqual({k for k in a if a[k] != b[k]}, {slot})

    def test_grid_oracle(self):
        self.assertEqual(checks.grid(3, True, True)["checks"]["transcripts"], 2653)

    def test_powers_and_duplicates(self):
        rng = Random(2307)
        for _ in range(150):
            rows = {}
            for i in range(rng.randint(1, 7)):
                names = rng.sample(range(4), rng.choice((1, 2)))
                rows[i] = tuple(sorted(x for x in names for _ in range(rng.randint(1, 3))))
            always = True
            for values in product((0, 2), repeat=4):
                truth = checks.amounts(rows, values)
                result = policy.prefix(rows, {}, truth.__getitem__)
                always &= not result.unresolved
            self.assertEqual(always, policy.star_forest(rows))
        with self.assertRaises(ValueError):
            policy.star_forest({"a": (0, 1, 2)})


class Purchase(unittest.TestCase):
    def test_double_star_stalls_or_finishes(self):
        rows = {0: (0, 1), 1: (1, 2), 2: (2, 3)}
        stuck = policy.prefix(rows, {}, {0: 0, 1: 0, 2: 0}.__getitem__)
        self.assertEqual(stuck.purchased, {1: 0})
        self.assertEqual(stuck.unresolved, (0, 2))
        complete = policy.prefix(rows, {}, {0: 0, 1: 6, 2: 0}.__getitem__)
        self.assertEqual(complete.purchased, {0: 0, 1: 6, 2: 0})
        self.assertFalse(complete.unresolved)
        self.assertEqual([r["mandatory"] for r in complete.rounds], [1, 2])
        with self.assertRaisesRegex(ValueError, "support search budget"):
            logic.classify(rows, {}, cap=1)

    def test_refusal_does_not_imply_zero(self):
        rows = {0: (0, 1), 1: (1,), 2: (1, 2)}
        dead = policy.prefix(rows, {}, {0: 10, 1: None, 2: 4}.get)
        self.assertEqual(dead.unavailable, (1,))
        self.assertEqual(dead.purchased, {0: 10, 2: 4})
        self.assertFalse(dead.inferred)
        inferred = policy.prefix(rows, {}, {1: 0}.get)
        self.assertEqual(inferred.inferred, {0: 0, 2: 0})
        with self.assertRaisesRegex(ValueError, "bad purchase"):
            policy.prefix(rows, {}, {1: True}.get)
        with self.assertRaisesRegex(ValueError, "wrong branch"):
            replay.normalize(rows, {1: 2}, {1: 3})

    def test_price_forecasts(self):
        rows = {0: (0,), 1: (0, 1), 2: (2,), 3: (1, 3)}
        copies = {0: 1, 1: 2, 2: 3, 3: 1}
        self.assertEqual(forecast.middle(Counter({9: 1, 2: 1})), 2)
        self.assertEqual(forecast.middle(Counter()), 1)
        self.assertEqual(forecast.row_estimate(rows, {0: 2, 1: 10, 2: 0}),
                         ({0: 2, 1: 5, 2: 0, 3: 2}, 3))
        forecasts, seen = forecast.work_estimate(rows, copies, {0: 8, 1: 13})
        self.assertEqual(forecasts, dict.fromkeys(range(4), Fraction(13, 4)))
        self.assertEqual(seen, 2)
        with self.assertRaisesRegex(ValueError, "disagreeing component evidence"):
            forecast.row_estimate({0: (0,), 1: (0,)}, {0: 1, 1: 2})

    def test_failures_remain_uncredited(self):
        rows = {0: (0,), 1: (0, 1), 2: (1,), 3: (1, 1)}
        observed = {0: 3, 1: 15, 3: 25}
        charged, failed, skipped = replay.resolve(rows, {}, [2, 0, 1, 3], observed.get)
        self.assertEqual((charged, failed, skipped), ({0: 3, 1: 15}, {2}, {3: 25}))
        charged, failed, skipped = replay.resolve(rows, {}, [1, 0, 2, 3], observed.get)
        self.assertEqual((charged, failed, skipped), ({0: 3, 1: 15}, set(), {2: 5, 3: 25}))
        disposition = replay.disposition(skipped, observed)
        self.assertEqual((disposition["checked"], disposition["failed_without_credit"]), (1, 1))
        with self.assertRaisesRegex(ValueError, "changed the answer"):
            replay.disposition(skipped, observed | {3: 9})


if __name__ == "__main__":
    unittest.main()
