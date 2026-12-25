"""Exhaust every order of the small continuation checks, including tied prices."""

from itertools import permutations, product
import unittest

from . import chain_predict as estimate


class Prediction(unittest.TestCase):
    def test_price_set_matches_every_order(self):
        for size in range(1, 6):
            for prices in product((2, 4, 6), repeat=size):
                for inverse in range(1, sum(prices) + 2):
                    outcomes = set()
                    for order in set(permutations(prices)):
                        spent = 0
                        for block in order:
                            if spent + block >= inverse:
                                outcomes.add(inverse + spent)
                                break
                            spent += block
                        else:
                            outcomes.add(2 * spent)
                    self.assertEqual(estimate.race(prices, inverse), outcomes)

    def test_supports_and_missing_keys(self):
        report = estimate.predict_blocks()
        self.assertEqual(report["late"]["race"], [7, 9])
        self.assertEqual(report["empty"]["tail"], 0)
        self.assertEqual(report["global_only"]["tail"], 113)
        self.assertEqual(report["global_only"]["race"], [0])
        self.assertEqual(report["heavy"]["parents"], 128)
        self.assertEqual(report["heavy"]["qualified"], 64)
        self.assertEqual(report["rare"]["race"], [5])
        self.assertEqual(report["many_owners"]["race"], [8])
        self.assertEqual(report["two_light"]["race"], [4])

    def test_changed_work_is_detected(self):
        attempts = []
        for name, prediction in estimate.predict_blocks().items():
            for mode in ("chain", "chain-reverse", "chain-race"):
                work = prediction.copy()
                if mode == "chain-race":
                    work["reverse"] = min(work["forward"], work["reverse"])
                    work["forward"] = work["race"][0] - work["reverse"]
                attempts.append(dict(case=name, mode=mode, work=work))
        self.assertEqual(estimate.verify(attempts), estimate.predict_blocks())
        attempts[2]["work"]["forward"] += 1
        with self.assertRaises(ValueError):
            estimate.verify(attempts)
