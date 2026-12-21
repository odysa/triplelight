"""Adversarial reciprocal geometry and two-role charge tests."""

from itertools import product
import unittest

from duplex_inputs import check_pair, validate_questions
from duplex_adjacent import solve
from duplex_cut import Network, credits, optimize, scan
from duplex_exhaust import check, path_audit, shifted, small
from duplex_paths import legal, paths
from demand_model import Limits, Problem


def gap(call=64):
    local = ([120, 132, 120], [30, 99, 30])
    identity = {i: (i,) for i in range(3)}
    return (Problem(local[0], local[1], identity, [], [([0, 2], 1000)], Limits(call)),
            Problem(local[1], local[0], identity, [], [], Limits(call)))


class TwoRoleChecks(unittest.TestCase):
    def test_small_and_shifted_exhaustive(self):
        for instances, total, legal_count in ((small, 873, 2672), (shifted, 160, 5479)):
            values = [check(case) for case in instances()]
            self.assertEqual((len(values), sum(values)), (total, legal_count))

    def test_small_structures(self):
        self.assertEqual(path_audit(8), {"geometries": 138699, "offers": 80826, "seams": 320})

    def test_typed_and_conditional_raw_gap(self):
        pair = gap()
        typed, optimistic, chosen, bounds = optimize(pair)
        self.assertEqual(typed.chosen, (set(range(3)), set()))
        self.assertEqual(chosen, ({0, 2}, {1}))
        self.assertEqual((typed.gain, optimistic.gain, bounds["best"]), (314000, 356000, 323000))
        self.assertEqual((bounds["gap"], bounds["cuts"]), (0, 3))
        _, _, _, unresolved = optimize(pair, budget=1)
        self.assertEqual((unresolved["best"], unresolved["gap"]), (314000, 42000))
        _, disputed = scan(pair, optimistic.chosen, "floor")
        allowance = credits(pair, disputed)
        self.assertEqual(allowance, {(1, 1): 42_000})
        second, _ = Network(pair, allowance).solve("floor", {})
        self.assertEqual(second.gain, bounds["best"])
        for cost in (0, 1, 22):
            native, floor, _, audit = optimize(gap(cost))
            self.assertEqual((native.gain, floor.gain, audit["cuts"]), (audit["best"], audit["best"], 1))

    def test_submodularity_fails_after_complement(self):
        pair = gap()
        prices = {}
        for active, native in product((False, True), repeat=2):
            chosen = ({0, 2} if active else {0}, set() if native else {1})
            prices[active, native] = -scan(pair, chosen)[0]
        difference = prices[0, 0] + prices[1, 1] - prices[0, 1] - prices[1, 0]
        self.assertEqual(difference, 42000)

    def test_forced_loss_still_requires_legal_cuts(self):
        pair = (Problem([30], [4000], {0: (0,)}, [], [([0], 5000)], Limits(256)),
                Problem([4000], [30], {0: (0,)}, [], [], Limits(256)))
        value, _ = Network(pair).solve("floor", {(0, 0): True})
        self.assertEqual(value.chosen, ({0}, set()))
        self.assertLess(value.gain, 0)

    def test_chain_with_an_ineligible_middle_frame(self):
        sides = (Problem([100, 110, 120], [40, 50, 60], {0: (0, 1), 1: (1, 2)},
                         [1], [([0, 1], 1000)], Limits(64)),
                 Problem([40, 50, 60], [100, 110, 120], {}, [], [], Limits(64)))
        self.assertEqual(list(paths(sides)), [[(0, 0), (1, 1), (0, 1)]])
        self.assertEqual(solve(sides)[0], ({0, 1}, set()))
        check(sides)

    def test_unsupported_geometry(self):
        for starts in (({0: 0, 1: 1}, {}), ({0: 1}, {0: 0}), ({0: 3}, {}), ({0: -1}, {})):
            with self.assertRaises(ValueError):
                check_pair(starts, 4, 2)
        pair = gap()
        self.assertFalse(legal(pair, ({0}, {0})))
        with self.assertRaises(ValueError):
            scan(pair, ({0}, {0}))
        with self.assertRaises(ValueError):
            optimize(pair, budget=0)
        with self.assertRaises(ValueError):
            validate_questions({"requests": {"packet": []}}, 3, True)
