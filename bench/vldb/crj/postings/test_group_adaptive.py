"""Replay complete adaptive decisions and audit the finite-game proof."""
from fractions import Fraction as F
from itertools import product
import json
import unittest

from . import group_adaptive as adaptive, group_adaptive_search as search, group_swap as swaps
from .group_random import Game
from .group_random_report import DIRECTORY, panel


def simulate(instance, allocation, order):
    """Visit each scheduled and mandatory label until a certificate appears."""
    groups = [g for g, count in enumerate(instance.counts) for _ in range(count)]
    old = list(range(len(allocation)))
    if len(order) != len(set(order)) or len(order) > instance.s:
        raise ValueError("invalid number of incumbent probes")
    if instance.charged and [groups[j] for j in order] != sorted(groups[j] for j in order):
        raise ValueError("the schedule would revisit a sign word")

    def execute(chosen, sweep):
        observed = cost = 0
        for g, size in enumerate(instance.counts):
            cost += int(instance.charged)
            for j in chosen:
                if (groups[j] if instance.charged else 0) == g:
                    cost += 1
                    observed += allocation[j]
                    if observed == sum(allocation):
                        return cost
            if sweep:
                cost += instance.width-size
        return cost

    cost = execute(order, True)
    if cost > instance.cap:
        raise AssertionError("cap exceeded during weighing")
    return cost-execute(old, False)


class SwapRegret(unittest.TestCase):
    def test_all_splits_through_one_rank_past_the_certificate(self):
        for case, swap in ((panel(4), 3), (panel(4, False), 3), (Game(6, (2,)+(5,)*11, 3, True), 2)):
            rule = swaps.strategy(case, 6)
            self.assertEqual(rule.t, swap)
            self.assertLess(rule.bound, rule.ordered)
            loss = []
            for x in product(range(7), repeat=case.s+1):
                if sum(x) > 6:
                    continue
                allocation = (*x, 6-sum(x))
                moves = list(rule.attempts(allocation))
                self.assertEqual(sum(p for p, _ in moves), 1)
                self.assertTrue(all(p > 0 for p, _ in moves))
                loss.append(sum(p*simulate(case, allocation, seq) for p, seq in moves))
            self.assertEqual(len(loss), 210)
            self.assertEqual(max(loss), rule.bound)

    def test_switch_near_a_group_boundary_and_rejected_cases(self):
        self.assertEqual(swaps.strategy(panel(18), 25).t, 16)
        self.assertEqual(swaps.strategy(panel(20), 27).t, 16)
        for instance, excess in [(panel(4), 3), (panel(4), 200), (Game(6, (1, 5, 5), 2, True), 3)]:
            with self.assertRaises(ValueError):
                swaps.strategy(instance, excess)


class AdaptiveCertificate(unittest.TestCase):
    def setUp(self):
        self.proposed = json.loads((DIRECTORY / "trees.json").read_bytes())

    def test_charged_and_free_equilibria(self):
        for name, h in (("charged", 61), ("free", 58)):
            case = panel(4, name == "charged")
            self.assertEqual(case.cap-case.s-case.charged, h)
            result = adaptive.verify(case.charged, self.proposed[name])
            optimal = F(result["regret"])
            self.assertEqual(result["splits"], 84)
            self.assertEqual(result["adversary"], 57)
            self.assertLess(F(result["tail_bound"]), optimal)
            self.assertLess(optimal, swaps.strategy(case, 6).bound)
            self.assertEqual(int(optimal*10**6), 57072972 if case.charged else 54076849)

    def test_malformed_decisions_and_duplicate_constraints(self):
        for code in ("", 0, "9", "1", "00", "1100000000000", "123000000"):
            with self.assertRaises(ValueError):
                adaptive.decode(code)
        basis = self.proposed["charged"]
        basis["rows"][1] = basis["rows"][0]
        with self.assertRaises(ValueError):
            adaptive.verify(True, basis)
        basis = self.proposed["free"]
        basis["trees"][1] = basis["trees"][0]
        with self.assertRaises(ValueError):
            adaptive.verify(False, basis)

    def test_adaptive_response_against_an_independent_tree_generator(self):
        h = 61
        decision = search.pricing(h)
        n = len(adaptive.SPLITS)
        for prior in ([1]*n, [int(i % 11 == 0) for i in range(n)], [1]+[0]*(n-1), list(range(n))):
            weights = [F(x, sum(prior)) for x in prior]
            gain, code = decision(weights)
            plan = adaptive.decode(code)
            self.assertEqual(gain, sum(w*adaptive.play(plan, x, h)
                                       for x, w in zip(adaptive.SPLITS, weights, strict=True)))
            expected = sum((h-i)*w for i, w in zip(adaptive.LAST, weights, strict=True))
            self.assertEqual(adaptive.response(weights, h), expected-gain)
