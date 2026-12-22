import unittest
from decimal import Decimal, localcontext
from fractions import Fraction
from itertools import combinations
from random import Random

from . import cover, finite, policy, score


def make(rows, prices=None):
    rows = dict(enumerate(rows))
    return cover.Cover(rows, prices or dict.fromkeys(set().union(*rows.values()), 1))


class Posted(unittest.TestCase):
    def test_rejected_inputs(self):
        for rows, prices in [
            ([], {}),
            ([()], {}),
            ([(0, 1, 2)], {}),
            ([(0, 1)], {1: 1}),
            ([(0, 1)], {0: 0, 1: 1}),
            ([(0, 1)], {0: 2.5, 1: 3}),
        ]:
            with self.assertRaises(ValueError):
                make(rows, prices)
        graph = make([(0,), (1,), (0, 1)])
        for values in ([None, 1, 1], [1, 1, 0], [1, 0, 1], [0, -1, 0]):
            with self.assertRaises(ValueError):
                policy.purchase(graph, values.__getitem__)

    def test_matching_augment(self):
        graph = make([(0,), (1,), (0, 2), (0, 3), (1, 2)])
        self.assertEqual(graph.centers, {0, 1})
        self.assertEqual(len(graph.groups), 2)
        self.assertEqual(graph.groups[0] & graph.groups[1], {2})
        self.assertEqual(policy.purchase(graph, lambda _: 0), dict.fromkeys(graph.rows, 0))

    def test_exposure_requires_a_neighbor(self):
        graph = make([(0, 2), (1, 2), (0, 3)], {0: 1, 1: 1, 2: 4, 3: 3})
        self.assertEqual(graph.repairs, {2})
        self.assertEqual(graph.centers, {0, 1, 2})

    def test_multiple_witnesses(self):
        rows = [(0, 1), (2, 3), (0, 4), (2, 4), (1, 5), (3, 6)]
        graph = make(rows)
        answers = dict(enumerate([0, 0, 0, 0, 1, 1]))
        initial = policy.close(graph, graph.centers, answers.__getitem__)
        self.assertEqual(initial.unresolved, {4, 5, 6})
        need = score.optimal(graph, answers)
        self.assertEqual(graph.outside - need, {4})
        out, stats, _ = score.outcomes(graph, answers, need, exact_rows=dict(enumerate(rows)))
        self.assertGreater(stats["nondeterministic"], 1)
        self.assertEqual(sum(p["inverse"] for key, p in out.items() if 4 in key), Fraction(2, 3))
        with self.assertRaisesRegex(ValueError, "state limit"):
            score.outcomes(graph, answers, need, limit=1)
        with self.assertRaisesRegex(ValueError, "unsettled"):
            policy.predictions(graph, initial)

    def test_exposed_stays_in_score(self):
        graph = make([(0, 1), (0, 2), (0, 3), (1, 2), (1, 4)])
        post = policy.close(graph, graph.centers | {2, 3}, lambda _: 0)
        self.assertEqual(post.unresolved, {4})
        self.assertFalse(post.claimed)
        self.assertEqual(policy.transitions(graph, post), {1: ({4}, 2)})

    def test_positive_center_claims_neighbors(self):
        graph = make([(0,), (1,), (0, 2), (0, 3), (1, 2), (1, 4)])
        rows = {k: 0 for k in graph.rows}
        rows[0] = 1
        post = policy.close(graph, graph.centers, rows.__getitem__)
        self.assertEqual(post.claimed, {2, 3})
        self.assertFalse(post.unresolved)

    def test_online_draws(self):
        rows = list(combinations(range(4), 2)) + [(v, v+4) for v in range(4)]
        graph = make(rows)
        rng = Random(718)
        for q in (None, 64, 97, 128):
            calls = []
            actual = dict(enumerate([0] * 9 + [2**140 + 17]))

            def acquire(k):
                self.assertNotIn(k, calls)
                calls.append(k)
                return actual[k]

            self.assertEqual(policy.purchase(graph, acquire, exponent=q, draw=rng.randrange), actual)
            self.assertIn(9, calls)
        with self.assertRaisesRegex(ValueError, "invalid random draw"):
            policy.purchase(graph, lambda _: 0, exponent=64, draw=lambda n: n)

    def test_powered_and_duplicate_labels(self):
        rows = dict(enumerate([(0, 0), (0, 1), (0, 1), (0, 0, 1)]))
        graph = make(rows.values())
        data = {0: 4, 1: 6, 2: 6, 3: 12}
        self.assertEqual(policy.purchase(graph, data.__getitem__), data)
        score.outcomes(graph, data, {0, 1}, exact_rows=rows)

    def test_rounding(self):
        for n in (2, 5, 7, 16, 87):
            for high in (5, 8, 32, 955, 23152):
                graph = make([(v,) for v in range(n)], {v: high if v else 5 for v in range(n)})
                with localcontext() as ctx:
                    ctx.prec = 80
                    spread = Decimal(high) / 5
                    root = (n / spread).sqrt()
                    p = 2*(1+root)/(1+2*root) if spread <= n else 4*spread/(n+2*spread)
                    self.assertEqual(policy.tuned(graph), int(p*64 + Decimal("0.5")))
        for q in range(64, 129):
            for d in (1, 2, 3, 2**31-1, 2**64):
                denom = Fraction(65536, 1) / policy.rate(d, q)
                self.assertEqual(denom.denominator, 1)
                self.assertLess((denom-1)**64, d**q << 1024)
                self.assertGreaterEqual(denom**64, d**q << 1024)

    def test_disclosures_and_hidden_leaf(self):
        data = finite.grid([[(0,), (0, 1)], [(0, 2), (1, 2)], [(0, 1), (1, 2), (2, 3), (3, 0)]])
        self.assertEqual(data["stats"]["catalogs"], 3)
        example = finite.lower(4, 3, 17)
        self.assertEqual(example["optimum"], 55)
        self.assertEqual(example["deterministic_max"], [208, 1])
        self.assertEqual(example["mean_each"], [263, 2])
