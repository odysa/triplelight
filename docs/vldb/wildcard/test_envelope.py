"""Exhaust small graphs and realize both extrema without an executor or a query planner."""

from itertools import product
from math import prod
from unittest import TestCase

from . import envelope, model, oracle
from .oracle import A, B, C, K, P, Q, R, W, X, Y, Z


def universe(label):
    return f"<https://example.org/{label}>".encode()


def graph(cells, tails, endpoint):
    """Each nonzero mask gets one root with its own mandatory witnesses."""
    mandatory = [(X, K, b"?x1")]
    triples, extra = set(), []
    for mask, n in enumerate(cells):
        for j in range(n):
            triples.add((universe(f"x{mask}"), K, universe(f"key{j}")))
    for i, suffix in enumerate(tails):
        y, z, w = [f"?x{3*i+j}".encode() for j in range(2, 5)]
        p, q, r = [universe(f"{name}{i}") for name in "pqr"]

        def node(level, rank):
            return universe(f"b{i}{level}{rank}")

        extra.extend([(X, p, y), (y, q, z)])
        for mask, n in enumerate(cells):
            if n and mask & (1 << i):
                triples.add((universe(f"x{mask}"), p, node("y", 0)))
        low = endpoint is None
        row = not low and (len(suffix) == 1 or endpoint & (1 << i))
        for j in range(suffix[0]):
            triples.add((node("y", 0 if row else j), q, node("z", j if row or low else 0)))
        if len(suffix) == 2:
            extra.append((z, r, w))
            for j in range(suffix[1]):
                triples.add((node("z", -1 if low else 0), r, node("w", j)))
    return oracle.document(mandatory, extra), triples


def sets(predicate):
    edges = [(u, predicate, v) for u, v in product([A, B], repeat=2)]
    return [{e for i, e in enumerate(edges) if mask & (1 << i)} for mask in range(16)]


class Envelope(TestCase):
    def test_all_relations_on_two_terms(self):
        for a, b in product(range(2), repeat=2):
            child = [(Y, Q, Z), (Z, Q, Y)][a]
            final = [(Z, R, W), (W, R, Z)][b]
            query = oracle.document([(X, K, C)], [(X, P, Y), child, final])
            for first, middle, last in product(sets(P), sets(Q), sets(R)):
                missing = 2 - len({s for s, _, _ in first})
                low, high, _ = envelope.optimize([missing, len(first)], [(len(middle), len(last))])
                rows = oracle.matches(query, {(A, K, C), (B, K, C)} | first | middle | last)
                self.assertLessEqual(low, len(rows))
                self.assertLessEqual(len(rows), high)

    def test_reused_predicates_still_obey_the_bounds(self):
        query = oracle.document([(X, K, C)], [(X, P, Y), (Y, P, Z), (W, P, Z)])
        for relation in sets(P):
            missing = 2 - len({s for s, _, _ in relation})
            low, high, _ = envelope.optimize([missing, len(relation)], [(len(relation),) * 2])
            n = len(oracle.matches(query, {(A, K, C), (B, K, C)} | relation))
            self.assertTrue(low <= n <= high)

    def test_attainment_with_fresh_predicates_and_nonuniform_weights(self):
        for t in (1, 2, 3):
            for k, tails in enumerate(product([(0,), (2,), (0, 3), (3, 2)], repeat=t)):
                cells = [(i * (2 * k + 1) + k) % 4 for i in range(1 << t)]
                low, high, choice = envelope.optimize(cells, tails)
                for endpoint, expected in ((None, low), (choice, high)):
                    query, triples = graph(cells, tails, endpoint)
                    source = model.recognize(query)
                    projections = [len(oracle.matches(q, triples)) for q in source.probes()]
                    self.assertEqual(model.masses(projections), cells)
                    actual = [tuple(len(oracle.matches(q, triples)) for q in group) for group in source.totals()]
                    self.assertEqual(actual, list(tails))
                    self.assertEqual(len(oracle.matches(query, triples)), expected)

    def test_choices_must_agree_across_masks(self):
        low, high, choice = envelope.optimize([0, 1, 1, 0], [(3, 3), (3, 3)])
        self.assertEqual((low, high), (6, 60))
        self.assertIn(choice, (1, 2))
        self.assertLess(high, 90)

    def test_tensor_matches_independent_cartesian_evaluation(self):
        tails = [(1, 5), (5, 0), (2,), (3, 3), (0, 4), (3, 2)]
        cells = [(j * j + 3 * j + 1) % 7 for j in range(1 << len(tails))]
        vertices = [envelope.endpoints(s) for s in tails]

        def price(choices):
            return sum(c * prod(vertices[i][p][(mask >> i) & 1] for i, p in enumerate(choices))
                       for mask, c in enumerate(cells))

        values = [price(choice) for choice in product((1, 2), repeat=len(tails))]
        self.assertEqual(envelope.optimize(cells, tails)[:2], (price([0] * len(tails)), max(values)))

    def test_zero_overflow_and_malformed(self):
        t = 1 << 40
        self.assertEqual(envelope.optimize([0, 1], [(t, t)])[:2], (1, 2*t-1))
        self.assertEqual(envelope.optimize([1, 0], [(t, t)])[:2], (t, t*t))
        self.assertEqual(envelope.optimize([0, 0], [(1 << 127, 1 << 126)])[:2], (0, 0))
        self.assertEqual(envelope.optimize([1, 3], [(0, 11)])[:2], (44, 44))
        for cells, tails in [([], []), ([0], [(1,)]), ([0, 2], [()]), ([0, 2], [(1, 2, 3)]),
                             ([0, -1], [(2, 4)]), ([0, 3], [(1, False)])]:
            with self.assertRaises(ValueError):
                envelope.optimize(cells, tails)
