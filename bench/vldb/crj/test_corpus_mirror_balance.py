"""Check every eight-arm layout and direct constructive cancellation."""
from math import factorial
import unittest

from corpus_mirror_balance import report, search, weights
from corpus_pack import RESULTS, encoded


class MirrorBalance(unittest.TestCase):
    def test_finite_search_matches_the_reflection_bound(self):
        data = report()
        self.assertEqual(encoded(data), (RESULTS / "crj-corpus/cohorts/balance.json").read_bytes())
        x = data["exhaustive"]
        self.assertEqual(x["second_orders"], factorial(8))
        self.assertEqual(x["single_control_designs"], 8 * factorial(8))
        self.assertEqual(x["best_two_controls"], (3, 4))
        self.assertEqual(x["valid_by_first_position"], [factorial(i) * factorial(7-i) for i in range(8)])
        self.assertEqual(data["observed_design"]["direct"]["main"]["meeting"], [1, 28])
        self.assertIsNone(data["observed_design"]["direct"]["disabled"]["meeting"])
        for pairs in data["proposed_design"]["direct"].values():
            self.assertTrue(all(4 * max(w) <= 3 * sum(w) for w in pairs.values()))

    def test_positive_weights_cancel_for_every_reflected_pair(self):
        for n in range(2, 9):
            order = list(range(n))
            reverse = order[::-1]
            square = lambda i: (2*i + 1 - 2*n)**2
            for i in order:
                for j, (x, y) in weights(order, reverse, i).items():
                    self.assertGreater(min(x, y), 0)
                    self.assertEqual(x * (square(i) - square(j)),
                                     y * (square(n-1-j) - square(n-1-i)))
        with self.assertRaises(ValueError):
            weights([0, 1], [1, 2], 0)
        self.assertEqual(search(4)["best_two_controls"], (3, 4))


if __name__ == "__main__":
    unittest.main()
