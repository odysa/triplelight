"""Differential checks of factor order, multiplicity, clipping and control traces."""
from copy import deepcopy
from itertools import combinations, product
from random import Random
import unittest

from .rectangle_checks import hub, trap, validate
from .reserve import MAX, evaluate, matching
from .traces import _covers, check
from .walks import Snapshot


class RectangleChecks(unittest.TestCase):
    def test_all_small_identity_holes(self):
        sets = [c for size in range(6) for c in combinations(range(5), size)]
        for left, right in product(sets, repeat=2):
            candidates = [(s, t) for s in left for t in right if s != t]
            actual = matching(left, right, False)
            self.assertTrue(set(actual) <= set(candidates))
            self.assertEqual(len({s for s, _ in actual}), len(actual))
            self.assertEqual(len({t for _, t in actual}), len(actual))
            self.assertEqual(len(actual), sum(map(len, _covers(candidates, False))))

    def test_weighted_against_expanded_bags(self):
        rng = Random(31731)
        for _ in range(100):
            nodes = range(6)
            edges = [p for p in product(nodes, repeat=2) if rng.random() < .19]
            graph = Snapshot(nodes, edges)
            left, right = [[(i, rng.randrange(1, 5)) for i in range(7) if rng.random() < .6]
                           for _ in range(2)]
            plus, inverse = (bool(rng.randrange(2)) for _ in range(2))
            reachable = graph.closure(dict(left), plus, inverse)
            expanded = [s for s, n in left for _ in range(n)], [t for t, n in right for _ in range(n)]
            expected = sum(t in reachable[s] for s, t in product(*expanded))
            for model, transpose in product(("first", "meeting", "direct"), (False, True)):
                result = evaluate(graph, left, right, model=model, transpose=transpose,
                                  plus=plus, inverse=inverse)
                self.assertEqual(result.count, expected)
                self.assertEqual(result.bulk + result.explicit, len(left) * len(right))

    def test_absent_predicate_star_and_off_graph_identity(self):
        graph = Snapshot(range(3), [], known=False)
        left, right = [(0, 2), (3, 4)], [(0, 3), (3, 5)]
        for plus in (True, False):
            _, _, results = validate(graph, left, right, plus=plus)
            for result in results.values():
                self.assertEqual(result.count, 0 if plus else 6)
                self.assertEqual(result.events, 0)

    def test_checked_product_sum_and_unreachable_mass(self):
        graph = Snapshot(range(4), [(0, 1), (0, 2)])
        self.assertEqual(evaluate(graph, [(0, MAX)], [(1, 1)]).count, MAX)
        self.assertEqual(evaluate(graph, [(0, MAX)], [(3, MAX)]).count, 0)
        for right in ([(1, 2)], [(1, 1), (2, 1)]):
            result = evaluate(graph, [(0, MAX)], right)
            self.assertEqual(result.failure, "overflow")
            self.assertIsNone(result.count)
        for bad in ([(0, 0)], [(1, 1), (0, 2)], [(0, 1), (0, 1)], [(0, True)]):
            with self.assertRaises(ValueError):
                evaluate(graph, bad, [(1, 1)])

    def test_budget_refusal_does_not_publish_a_partial_count(self):
        inputs = hub(12, 2)
        for cap in range(14):
            attempt = evaluate(*inputs, budget=cap)
            self.assertEqual(attempt.events, cap)
            self.assertIsNone(attempt.count)
            self.assertEqual(attempt.failure, "budget")
        complete = evaluate(*inputs, budget=14)
        self.assertEqual(complete.events, 14)
        self.assertEqual(complete.explicit, 0)
        self.assertEqual(complete.bulk, 24)
        self.assertEqual(complete.count, 72)

    def test_unreserved_counterexample_and_asymmetric_optima(self):
        self.assertEqual(trap(5), dict(m=5, optimum=13, unreserved=30, reserved=26))
        for m, n in ((1, 5), (9, 2), (3, 3)):
            opt, _, results = validate(*hub(m, n))
            self.assertEqual(opt, m + n)
            self.assertEqual(results["rows" if m >= n else "columns", "reserve"].events, opt)

    def test_strict_matched_trace(self):
        graph = Snapshot([0, 1, 2], [(0, 1), (1, 2)])
        batch = dict(pairs=[[0, 2], [0, 2]], plus=True, inverse=False)
        trace = dict(v=1, strategy="matched", predicate_known=True, pairs=[[0, 2]],
                     plus=True, inverse=False, zero=[], decisions=[[1, 0, 2, "meet", True]],
                     events=[[1, 0, 2, "f", 0, 1, 1, False], [1, 0, 2, "r", 2, 1, 1, False]])
        log = dict(strategy="matched", events=2, rounds=1, matched_pairs=1,
                   opened_forward=1, opened_reverse=1)
        self.assertEqual(check(graph, batch, trace, "matched", log)["matches"], 2)
        altered = deepcopy(trace)
        altered["events"][1][6] = True
        with self.assertRaisesRegex(ValueError, "incorrect events"):
            check(graph, batch, altered, "matched", log)
