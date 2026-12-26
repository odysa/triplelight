"""Finite dual and realized-action checks, including flexible rank charges."""
from collections import Counter
from fractions import Fraction as F
from itertools import accumulate, combinations_with_replacement, permutations
import unittest

from . import hub, probes
from .exact import advised
from .family import Family
from .pool import ranked, shared
from .rotations import draw, schedules


class Ranks(unittest.TestCase):
    def verify(self, ordinary, charges, b, scale):
        n = len(charges) + b
        solution = ranked(ordinary, charges, b, scale)
        self.assertEqual(sum(solution.prior), 1)

        def vector(r, order):
            losses = [ordinary[r]] + [F(0)] * n
            for j, i in enumerate(order):
                losses[1 + i] = scale * charges[j]
            return losses

        # Against the proposed adversarial prior, even the best pure
        # interleaving reduced to a gate order must pay the claimed value.
        count, worst, bayes = 0, [], []
        for r in range(n - b + 1):
            for order in permutations(range(r, n), n - b - r):
                count += 1
                losses = vector(r, order)
                worst.append(max(losses))
                bayes.append(sum(p * c for p, c in zip(solution.prior, losses, strict=True)))
        self.assertEqual(1 + min(worst), solution.deterministic)
        self.assertEqual(1 + min(bayes), solution.randomized)

        expected, mass = [F(0)] * (n + 1), F(0)
        for p, action in schedules(solution):
            self.assertGreater(p, 0)
            mass += p
            self.assertEqual(len(action.hints), b)
            self.assertEqual(sorted((*action.hints, *action.order)), list(range(action.reverse, n)))
            for i, cost in enumerate(vector(action.reverse, action.order)):
                expected[i] += p * cost
        self.assertEqual(mass, 1)
        self.assertEqual(set(expected), {solution.randomized - 1})
        return count

    def test_all_small_rank_actions(self):
        cases = actions = 0
        for n in range(1, 5):
            for b in range(n + 1):
                t = n - b
                for charges in combinations_with_replacement((1, 2, 4), t):
                    for steps in ([1] * t, range(1, t + 1), range(t, 0, -1)):
                        ordinary = tuple(accumulate(steps, initial=0))
                        actions += self.verify(ordinary, charges, b, F(3, 5))
                        cases += 1
        self.assertEqual((cases, actions), (207, 3480))

    def test_exact_rational_mixed_curvature(self):
        costs = (F(1, 3), F(1, 3), F(7, 8), F(9, 8), F(23, 3))
        self.verify((0, F(2, 7), 3, 4, 5, F(51, 10)), costs, 1, F(13, 17))

    def test_sampler_exact_integer_choices(self):
        # Exercise the split/whole mixture and several support shapes.
        class NeedChoice(Exception):
            pass

        for solution in (ranked((0, 1, 2), (1, 2), 1), ranked((0,), (), 2),
                         ranked((0, 1, 3), (1, 1), 0)):
            explicit, sampled = Counter(), Counter()
            for weight, action in schedules(solution):
                explicit[action] += weight

            def explore(prefix, weight):
                coins = iter(prefix)

                def choose(n):
                    try:
                        return next(coins)
                    except StopIteration:
                        raise NeedChoice(n) from None

                try:
                    sampled[draw(solution, choose)] += weight
                except NeedChoice as need:
                    n, = need.args
                    for i in range(n):
                        explore((*prefix, i), weight / n)

            explore((), F(1))
            self.assertEqual(sampled, explicit)

    def test_invalid_inputs(self):
        for case in (((0, 0), (1,), 0), ((0, 1, 2), (2, 1), 0),
                     ((0, 1), (0,), 1), ((0, 1), (1,), -1),
                     ((1, 2), (1,), 1), ((0, 1), (1,), 1, 0),
                     ((0, 1), (1.1,), 1), ((0,), (), 0)):
            with self.assertRaises(ValueError):
                ranked(*case)


class SharedHub(unittest.TestCase):
    def test_actual_paid_schedules(self):
        for n, h, length in ((2, 1, 7), (3, 2, 11), (5, 7, 85), (8, 1, 31)):
            f = Family(n, h, length)
            worlds = [probes.instance(f, i) for i in (None, *range(n))]
            for b in range(n + 1):
                solution = shared(f, b)
                control = hub.bounds(f, b)
                self.assertEqual(solution.deterministic, control.deterministic)
                self.assertLessEqual(solution.randomized, control.mixture)
                if control.certified:
                    self.assertEqual(solution.randomized, control.mixture)
                strategy = list(schedules(solution))
                for i, data in enumerate(worlds):
                    cost = sum(p * hub.run(f, data, b, action) for p, action in strategy)
                    self.assertEqual(cost / (f.short if i else f.cells), solution.randomized)

    def test_every_adaptive_interleaving_under_cells_only_relaxation(self):
        for length, b, total in ((7, 0, 7509), (7, 1, 16233), (7, 2, 24390), (15, 1, 31713)):
            f = Family(2, 1, length)
            s = shared(f, b)
            trial = advised(f, b, s.prior, cells_only=True)
            self.assertEqual(trial, (s.deterministic, s.randomized, total))

    def test_table(self):
        for f, b, baseline, opt in (
            (Family(3, 2, 11), 1, F(1117, 977), F(145, 128)),
            (Family(5, 7, 85), 2, F(2827, 2422), F(2827, 2422)),
            (Family(8, 1, 31), 2, F(745, 619), F(18177883, 15556264)),
        ):
            self.assertEqual(hub.bounds(f, b).mixture, baseline)
            self.assertEqual(shared(f, b).randomized, opt)

    def test_previous_counterexample(self):
        f = Family(2, 1, 7)
        s = shared(f, 0)
        self.assertEqual(s.randomized, F(1241, 1016))
        self.assertEqual(s.prior, tuple(F(x, 1016) for x in (855, 21, 140)))
        by_depth = {action.reverse: p for p, action in schedules(s)}
        self.assertEqual(by_depth, {i: F(x, 1016) for i, x in enumerate((105, 70, 841))})
