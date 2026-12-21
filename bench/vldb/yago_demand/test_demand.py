"""Constructive separations among independent, unrestricted and capped placement."""

from functools import partial
import unittest

from demand_exhaust import check, irregular, overlap, small
from demand_model import Limits, Problem
from demand_solver import bounded, unrestricted


def uniform(local, donors, limits, *, requests=None):
    count = len(donors) - 1
    return Problem([local] * count, donors, {i: (i, i + 1) for i in range(count)}, range(1, count),
                   [(range(count), 1000)] if requests is None else requests, limits)


class Placement(unittest.TestCase):
    def test_all_tiny_layouts_donor_supersets_and_batches(self):
        for source, count, layouts in ((small, 2304, 18432), (irregular, 256, 3581), (overlap, 160, 4584)):
            checked = [check(case) for case in source()]
            self.assertEqual((len(checked), sum(checked)), (count, layouts))

    def test_overread_in_cut_only(self):
        case = Problem([68, 68], [40, 30, 40], {0: (0,), 1: (2,)}, [], [([0, 1], 1000)], Limits(56))
        self.assertFalse(case.independent())
        chosen, graph = unrestricted(case)
        self.assertEqual(chosen, {0, 1})
        self.assertEqual(graph["nodes"], 6)  # No vertex for the 30-byte gap.
        self.assertEqual(case.evaluate(chosen, case.uncapped_charge)["gain"], 18_000)
        self.assertFalse(bounded(case))

    def test_three_offer_separation(self):
        case = uniform(60, [40] * 4, Limits(0, 2))
        self.assertFalse(case.independent())
        chosen, _ = unrestricted(case)
        self.assertEqual(case.evaluate(chosen, case.uncapped_charge)["gain"], 68_000)
        self.assertEqual(case.evaluate(chosen, case.batch_charge)["gain"], 28_000)
        self.assertEqual(case.evaluate(bounded(case), case.batch_charge)["gain"], 32_000)
        self.assertEqual(bounded(case, True), {0, 1, 2})

    def test_cap_breaks_submodularity_even_with_cross_batch_carry(self):
        for k in (2, 16):
            case = uniform(60, [40] * (k + 2), Limits(1, k))
            x, y = set(range(k)), set(range(1, k + 1))
            for reuse in (False, True):
                charge = partial(case.batch_charge, ranks=range(k + 1), reuse=reuse)
                difference = charge(x | y) + charge(x & y) - charge(x) - charge(y)
                self.assertEqual(difference, 1 if reuse else 41)

    def test_longest_is_exact_with_carry_only(self):
        case = uniform(100, [40, 30, 70, 40], Limits(10, 2))
        args = ({0, 1, 2}, range(3))
        self.assertEqual(case.batch_charge(*args), 230)
        self.assertEqual(case.greedy_charge(*args), 270)
        self.assertEqual(case.batch_charge(*args, reuse=True), 200)
        self.assertEqual(case.greedy_charge(*args, reuse=True), 200)
        self.assertEqual(case.batch_charge(*args, reuse=True, cuts={1, 2}), 210)

    def test_unused_storage_and_repeat_demand(self):
        case = uniform(30, [32] * 5, Limits(13), requests=[([1], 0), ([2], 300), ([2], 700)])
        self.assertEqual(case.queries, (((2,), 1000),))
        self.assertEqual(bounded(case), {0, 1, 3})
        self.assertEqual(unrestricted(case)[0], {0, 1, 3})

    def test_malformed_geometry(self):
        for sizes, donors, offers, links, requests in (
                ([22], [1], {0: (0,)}, [], []),
                ([30], [0], {}, [], []),
                ([80], [50, 50], {0: (1, 0)}, [], []),
                ([80], [80, 21], {0: (0, 1)}, [], []),
                ([80, 60], [1, 2], {0: (0, 1), 1: (0, 1)}, [1], []),
                ([40], [40], {}, [], [([0, 0], 5)]),
                ([40], [40], {}, [], [([0], -1)])):
            with self.assertRaises(ValueError):
                Problem(sizes, donors, offers, links, requests, Limits(0, 16, 100))
        for invalid in ((True, 1, 2), (0, 0, 1), (-1, 16, 10)):
            with self.assertRaises(ValueError):
                Limits(*invalid)
        case = uniform(60, [40, 40], Limits(1))
        with self.assertRaises(ValueError):
            case.evaluate({4}, case.batch_charge)
