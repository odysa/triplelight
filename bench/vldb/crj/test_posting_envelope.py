"""Exact policy lower envelopes and sensitivity to the tuning knob."""
from fractions import Fraction
from itertools import product
import unittest

from posting_envelope import envelope, interval, tuning


class Bounds(unittest.TestCase):
    def test_tied_single_point_and_parallel_dominations(self):
        lines = {"q": dict(base=[2, 2], early=[0, 4], late=[4, 0], equal=[2, 2], lost=[3, 2])}
        profile = envelope(lines)
        self.assertEqual(profile["at_price"]["1"]["ties"]["q"], ["base", "early", "late", "equal"])
        self.assertEqual(profile["best_every_query"]["base"]["lower"], (1, 1))
        self.assertEqual(profile["best_every_query"]["base"]["upper"], (1, 1))
        self.assertIsNone(profile["best_every_query"]["lost"])

    def test_fractional_and_uniform_constraints(self):
        lines = {"q1": dict(a=[3, 2], b=[2, 5]), "q2": dict(a=[3, 1], b=[5, 0])}
        profile = envelope(lines)
        self.assertEqual(profile["best_total"]["a"]["lower"], (0, 1))
        self.assertEqual(profile["best_every_query"]["a"]["lower"], (1, 3))
        self.assertEqual(profile["best_every_query"]["a"]["upper"], (2, 1))
        self.assertIsNone(profile["best_every_query"]["b"])
        self.assertEqual(profile["at_price"]["4"]["strictly_above_minimum"]["a"], ["q2"])

    def test_all_small_pairs_against_direct_inequalities(self):
        probes = [Fraction(x, d) for x in range(6) for d in range(1, 4)]
        for e, i, f, j in product(range(4), repeat=4):
            segment = interval("a", {"q": {"a": (e, i), "b": (f, j)}})
            for p in probes:
                active = (segment is not None and Fraction(*segment["lower"]) <= p
                          and (segment["upper"] is None or p <= Fraction(*segment["upper"])))
                self.assertEqual(active, e + p * i <= f + p * j)

    def test_tuning_and_missing_candidates(self):
        lines = {"q": {"weighted1-paired": (8, 3), "weighted4-paired": (4, 2), "weighted16-paired": (5, 2)}}
        result = tuning(lines, "paired")["metrics"]
        self.assertEqual(result["events"]["nonmonotone"], {"q": [8, 4, 5]})
        self.assertEqual(result["items"]["tied_steps"], {"q": [3, 2, 2]})
        self.assertFalse(result["items"]["nonmonotone"])
        self.assertIsNone(envelope({}))
        self.assertIsNone(tuning({}, "paired"))
        with self.assertRaisesRegex(ValueError, "incomplete"):
            envelope({"q": dict(a=[0, 1]), "r": dict(b=[0, 1])})
        with self.assertRaisesRegex(ValueError, "invalid"):
            envelope({"q": dict(a=[True, 1])})


if __name__ == "__main__":
    unittest.main()
