"""Mixed positives, double closures, arithmetic guards and sharp retirement examples."""
import unittest

from .rectangle_checks import oracle
from .retire_checks import bridge, chains, compare
from .retire_units import _inputs
from .retirement import evaluate
from .walks import Snapshot


class Retirement(unittest.TestCase):
    def test_prepaid_singleton_is_replaced(self):
        graph, left, right, answer = _inputs("singleton", 0)
        _, result, choices = compare(graph, left, right)
        self.assertEqual((result.count, answer), (15, 15))
        self.assertEqual(choices, [(2, 4, False), (3, 5, False)])
        self.assertEqual((result.closed_rows, result.closed_columns), (2, 2))
        self.assertEqual((result.forward_pairs, result.future_pairs, result.replaced_pairs), (1, 1, 1))

    def test_no_double_credit_for_unopened_positive(self):
        graph, left, right, _ = _inputs("unstarted", 0)
        _, result, _ = compare(graph, left, right)
        self.assertEqual((result.count, result.unopened, result.future_pairs), (15, 1, 0))
        self.assertEqual((result.closed_columns, result.negative_pairs), (1, 1))

    def test_negative_forest_and_unretired_positive_bridge(self):
        for n in (2, 3, 7):
            for inputs, visits, optimum in ((chains(n), 2 * n - 1, 5 * n - 2),
                                           (bridge(n), n * n, 6 * n)):
                old, new, _ = compare(*inputs)
                self.assertEqual((old.explicit, new.explicit), (n * n, visits))
                self.assertEqual(new.events, 10 * n - 4)
                self.assertEqual(oracle(*inputs, model="meeting")[1], optimum)

    def test_free_unknown_and_off_domain_identities(self):
        for known in (True, False):
            graph = Snapshot([0], [], known=known)
            args = graph, [(0, 2), (1, 5)], [(0, 3), (1, 7)]
            _, result, _ = compare(*args, plus=False)
            self.assertEqual((result.count, result.explicit), (6, 0))

    def test_budget_failure_drops_prepaid_results(self):
        graph, left, right, _ = _inputs("singleton", 0)
        for cap in range(16):
            initial, retired = [], []
            before = evaluate(graph, left, right, budget=cap, retire=False, trace=initial)
            after = evaluate(graph, left, right, budget=cap, trace=retired)
            self.assertEqual(initial, retired)
            self.assertEqual((after.failure, before.failure, after.count), ("budget", "budget", None))

    def test_large_provisional_mass_and_checked_final_count(self):
        graph, left, _, _ = _inputs("singleton", 0)
        right = [(4, 3), (5, (1 << 64) - 1)]
        self.assertEqual(evaluate(graph, left, right).count, 9)
        result = evaluate(graph, left, [(4, 1 << 63), (5, 3)])
        self.assertEqual((result.failure, result.count), ("overflow", None))
