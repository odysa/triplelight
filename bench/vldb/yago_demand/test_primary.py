"""Enumerate the coupled placement and both read partitions on small arbitrary workloads."""

from functools import partial
from random import Random
import unittest

from demand_exhaust import batch, partitions, subsets
from demand_inputs import extents
from demand_model import Limits, Problem
from demand_primary import cost
from demand_solver import bounded


def optimum(case, selected, reuse, cap):
    sizes = [22 if rank in selected else width for rank, width in enumerate(case.local)]
    price = 1000 * sum(sizes)
    for ranks, weight in case.queries:
        options = []
        active = [i for i in ranks if i in selected]
        for groups in partitions(ranks):
            if any(sum(sizes[i] for i in group) > cap for group in groups):
                continue
            splits = {group[0] for group in groups[1:]}
            charge = batch(case, active, reuse, splits) if active else 0
            options.append(case.limits.call * len(groups) + charge)
        price += weight * (min(options) + sum(sizes[i] for i in ranks))
    return price


def certify_layout(case, selected, reuse, cap):
    lengths = [22 if i in selected else size for i, size in enumerate(case.local)]
    donor = case.evaluate(selected, partial(case.batch_charge, reuse=reuse))["donor"]
    spans = list(extents(case.queries, range(len(lengths))))
    return cost(case, selected, lengths, spans, donor, reuse, cap=cap)


class CoupledReads(unittest.TestCase):
    def test_finite_group_bound_against_every_split(self):
        rng = Random(914)
        for _ in range(32):
            n = rng.randint(3, 5)
            sizes = [rng.randint(27, 80) for _ in range(n)]
            donors = [rng.randint(30, 70) for _ in range(n + 1)]
            requests = [(range(0, n), 110), (range(0, n - 1), 400), (range(1, n), 490)]
            offers = {i: (i, i + 1) for i in range(n)}
            limits = Limits(rng.randint(1, 150), rng.randint(2, 3), rng.randint(140, 185))
            case = Problem(sizes, donors, offers, range(1, n), requests, limits)
            cap = rng.randint(80, 160)
            for reuse in (False, True):
                selected = bounded(case, reuse)
                receipt = certify_layout(case, selected, reuse, cap)
                best = min(optimum(case, layout, reuse, cap) for layout in subsets(offers))
                realized = optimum(case, selected, reuse, cap)
                self.assertLessEqual(receipt["lower"], best)
                self.assertLessEqual(best, realized)
                self.assertLessEqual(realized, receipt["upper"])
                numerator, denominator = receipt["fraction"]
                self.assertLessEqual(receipt["upper"] * denominator, best * numerator)

    def test_keep_a_batch_whole_without_an_extra_call(self):
        case = Problem([30, 60, 60], [50] * 3, {1: (0, 1), 2: (1, 2)}, [2],
                       [(range(3), 1000)], Limits(10, 2, 150))
        for reuse in (False, True):
            receipt = certify_layout(case, {1, 2}, reuse, 60)
            self.assertEqual(receipt["extra"], 1000)
            self.assertEqual(receipt["aligned_extra"], 1000)
            self.assertEqual(receipt["forced_penalty"], 10_000 if reuse else 60_000)
            self.assertEqual(receipt["upper"] - receipt["lower"], 10_000)
            self.assertEqual(receipt["upper"], optimum(case, {1, 2}, reuse, 60))

    def test_forced_break_at_a_physical_hole(self):
        values = list(extents([((0, 1, 2, 4, 5), 130)], [4, 5, 3, 2, 0, 1]))
        self.assertEqual(values, [(0, 2, 130), (2, 3, 130), (4, 6, 130)])
