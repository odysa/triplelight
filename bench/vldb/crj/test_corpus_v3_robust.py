"""Exact policy envelopes, adversarial query frequencies, and the limits of fitting small panels."""
from copy import deepcopy
from fractions import Fraction as F
from itertools import combinations, product
import unittest

import corpus_price_game as game
import corpus_v3_robust as risk
from corpus_pack import encoded, parse


def two_arm_minimum(points):
    """Independent enumeration of all row-crossing weights for a two-column game."""
    a, b = points.values()
    choices = {F(0), F(1)}
    for i, j in combinations(range(len(a)), 2):
        divisor = a[i] - a[j] - b[i] + b[j]
        if divisor:
            t = F(b[j] - b[i], divisor)
            if 0 < t < 1:
                choices.add(t)
    return min(max(t*x + (1-t)*y for x, y in zip(a, b)) for t in choices)


class Risk(unittest.TestCase):
    def test_all_two_query_two_arm_panels(self):
        values = [(1, 1), (2, 1), (2, 2), (4, 1), (3, 2)]
        for a, b, c, d in product(values, repeat=4):
            q = dict(x=dict(A=a, B=b), y=dict(A=c, B=d))
            points, local = risk.endpoints(q)
            for mode, costs in ((False, points), (True, {k: [r[k] for r in local.values()] for k in points})):
                fitted = risk.fit(q, mode)
                self.assertEqual(fitted["mixed"]["ratio"], two_arm_minimum(costs))
                self.assertLessEqual(fitted["mixed"]["ratio"], fitted["pure"]["ratio"])
                weights = fitted["mixed"]["weights"]
                predictions = {key: risk.interpolate(row, weights) for key, row in q.items()}
                for p in (0, F(4, 3), 1, 4, 16, 10**9):
                    actual = [e+p*u for e, u in predictions.values()]
                    best = [min(e+p*u for e, u in row.values()) for row in q.values()]
                    ratio = max(x/y for x, y in zip(actual, best)) if mode else sum(actual)/sum(best)
                    self.assertLessEqual(ratio, fitted["mixed"]["ratio"])

    def test_nontrivial_mixture_with_replayable_dual(self):
        q = dict(a=dict(first=(6, 2), second=(4, 4)))
        fitted = risk.fit(q)
        self.assertEqual(fitted["pure"]["weights"], {"first": 1})
        mixed = fitted["mixed"]
        self.assertEqual(mixed, dict(weights=dict(first=F(2, 3), second=F(1, 3)), ratio=F(4, 3),
                                     certificate=[F(2, 3), F(2, 3)]))
        self.assertEqual(risk.study(q)["unavailable"], "no training complement")
        signed = parse(encoded(risk.exact(mixed)))
        self.assertEqual(signed["weights"]["first"], [2, 3])
        self.assertEqual(signed["ratio"], [4, 3])
        with self.assertRaisesRegex(ValueError, "supporting mixture"):
            risk.lower_bound(risk.endpoints(q)[0], F(3, 2))

    def test_three_arms_are_necessary_and_held_out_loss_doubles(self):
        q = {i: {a: [4 if i == a else 1, 1] for a in "abc"} for i in "abc"}
        full = risk.study(q, True)
        self.assertEqual(full["selected"]["pure"]["ratio"], 4)
        self.assertEqual(full["selected"]["mixed"]["weights"], {a: F(1, 3) for a in "abc"})
        self.assertEqual(full["fitted"]["mixed"]["any_mix_ratio"], 2)
        self.assertEqual(full["held_out"]["mixed"]["any_mix_ratio"], 4)
        self.assertEqual(full["held_out"]["mixed"]["at_price"]["1"]["excess"], 9)
        self.assertEqual(risk.study(q)["selected"]["mixed"]["weights"], {"a": 1})

    def test_holdout_changes_no_training_choice(self):
        q = dict(a=dict(x=(10, 8), y=(20, 1)), b=dict(x=(12, 8), y=(25, 3)), c=dict(x=(9, 2), y=(2, 1)))
        for any_mix in (False, True):
            original = risk.study(q, any_mix)
            changed = risk.study(q | dict(a=dict(x=(400, 100), y=(5, 1))), any_mix)
            for kind in ("mixed", "pure"):
                left, right = (r["folds"]["a"][kind] for r in (original, changed))
                self.assertEqual(left["weights"], right["weights"])
                self.assertEqual(left["training"], right["training"])
                self.assertNotEqual(left["expected"], right["expected"])

    def test_certificate_corruption_and_invalid_games(self):
        ratios = {"a": [1, 4], "b": [2, 1]}
        rows = ["x", "y"]
        result = game.solve(rows, ratios)
        weights, certificate, value = (result[n] for n in ("weights", "certificate", "ratio"))
        game.verify(rows, ratios, weights, certificate, value)
        for a, b in (({"c": 1}, certificate), (weights, {"x": 1}), ({"b": 1}, certificate)):
            with self.assertRaises(ValueError):
                game.verify(rows, ratios, a, b, value)
        for bad in ({}, {"a": [True, 1]}, {"a": [1, 1.5]}, {"a": [0, 1]}, {"a": [1]}):
            with self.assertRaises(ValueError):
                game.solve(rows, bad)

    def test_zero_endpoints_and_incomplete_panels(self):
        self.assertEqual(risk.study({}), dict(unavailable="no common queries"))
        q = dict(a=dict(x=[0, 0], y=[0, 0]))
        self.assertEqual(risk.study(q), dict(unavailable="zero endpoint"))
        q["b"] = dict(x=[1, 1], y=[1, 1])
        self.assertEqual(risk.study(q)["unavailable"], "zero training endpoint")
        self.assertEqual(risk.study(q, True), dict(unavailable="zero endpoint"))
        for changed in (dict(y=[1, 1]), dict(x=[1], y=[2, 1]), dict(x=[2, 1], y=[True, 0])):
            with self.assertRaises(ValueError):
                risk.study(q | dict(b=changed))

    def test_cross_model_panel_excludes_any_missing_alternative(self):
        sides = {}
        keys = ["x", "y", "z"]
        for side, excluded in (("paired", "x"), ("meeting", "z")):
            rows = {k: {a + "-" + side: (5, 4) for a in risk.SHARED} for k in keys if k != excluded}
            sides[side] = dict(profile=dict(events_items=rows), excluded=[excluded])
        job = dict(arms=dict(main=dict(normalized=dict.fromkeys(keys))), pricing=dict(comparisons=sides))
        result = risk.panel(job)
        self.assertEqual(result["joint"]["pooled"]["keys"], ["y"])
        self.assertEqual(result["joint"]["excluded"], ["x", "z"])
        self.assertEqual(result["paired"]["pooled"]["keys"], ["y", "z"])
        damaged = deepcopy(job)
        damaged["pricing"]["comparisons"]["meeting"]["profile"]["events_items"].pop("y")
        with self.assertRaisesRegex(ValueError, "wrong comparison family"):
            risk.panel(damaged)


if __name__ == "__main__":
    unittest.main()
