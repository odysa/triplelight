"""Fast examples. Use the documented replay commands for exhaustive checks."""

import unittest
from fractions import Fraction

from . import cases, experiment, minimax, model, refine, validate, whole


class FlowTests(unittest.TestCase):
    def test_sorted_input_and_groups(self):
        for row in ((1, 1), (2, 1), (-1,), ("text",)):
            with self.assertRaises(ValueError):
                model.Instance((row,), ((),))
        singleton = model.Instance(((1,),), ((),))
        for sizes in ((), (0, 1), (2,)):
            with self.assertRaises(ValueError):
                model.sweep(singleton, sizes)
        for value in (-1, 2):
            with self.assertRaises(ValueError):
                model.expected(singleton, value)

    def test_clipping_and_nonmaximal_whole_choice(self):
        primary = ((1,), (2, 3))
        fixed = ((3,), (1,))
        for rows, prices in ((fixed, (5, 6)), (fixed + ((2,),), (5, 5))):
            case = model.Instance(primary, rows)
            self.assertEqual(whole.both(case), prices)
            self.assertEqual(validate.comparator(case, True), prices)
            self.assertEqual(model.sweep(case, (len(rows),)).cost, 4 + 2 * len(rows))

    def test_empty_supported_and_unbounded(self):
        for primary, fixed, prices in (
            (((), ()), ((),), (2, 2)),
            (((1,), (2,)), ((),), (3, 3)),
            (((1, 2), (1,)), ((3,),), (5, 5)),
        ):
            case = model.Instance(primary, fixed)
            self.assertEqual(whole.both(case), prices)
            self.assertEqual(model.expected(case), prices[0])
        yes = model.Instance(((1, 2), (0, 3)), ((2, 3), (1, 2)))
        with self.assertRaisesRegex(ValueError, "supported primary center"):
            whole.both(yes)
        record = experiment.check("exhaustive", yes, list(cases.compositions(2)))
        self.assertEqual(record[0], 2)

    def test_all_groupings_through_four_spokes(self):
        for k in range(1, 5):
            for groups in cases.compositions(k):
                for n in (1, 2, 3):
                    experiment.check("serial", cases.serial(n, groups), [groups])
                if groups[-1] > 1:
                    case = cases.alternating(2, groups, 5)
                    experiment.check("alternating", case, [groups])
        example = experiment.check("static", cases.static(16), [(1, 1)])
        self.assertEqual(experiment.cost(example[2]), 33)
        self.assertEqual(example[3], 2)

    def test_both_sides_of_constant_probability_bounds(self):
        for n, k in ((2, 2), (2, 5), (3, 2), (4, 3)):
            fixtures = {"owners": minimax.alternating(n, k, 4, n)}
            if n == 2:
                fixtures["repeat"] = minimax.repeat(k, 4)
            else:
                fixtures["single"] = minimax.alternating(n, k, 4, 2)
                fixtures["sponsor"] = minimax.sponsor(n, k, 4, n - 1 if k == 2 else 2)
            p, ratio = minimax.policy(n, k)
            for name, case in fixtures.items():
                cost, _, expected, limits = refine.adversary(name, 4, case, {})
                self.assertEqual(Fraction(expected[-1]), validate.coin_tree(case, p))
                self.assertLessEqual(Fraction(expected[-1]), ratio * cost)
                if name in ("repeat", "sponsor"):
                    self.assertEqual(Fraction(limits[-1]), ratio)


if __name__ == "__main__":
    unittest.main()
