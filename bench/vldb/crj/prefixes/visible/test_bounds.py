"""Synthetic graph checks, including closure gaps and literal prefix-vector enumeration."""

from copy import deepcopy
from itertools import product
from random import Random
import unittest

from ...oracle.graph import Graph, complete
from ...oracle.replay import simulate
from ...postings.exhaustive import DEMANDS, brute
from ...postings.model import Prices
from ..prices import PRICES
from .bounds import Interval, reconstruct
from .observation import Observed


class Bounds(unittest.TestCase):
    def test_ambiguity_and_pooling(self):
        a, b, c, d = 10, 20, 30, 40
        demands = [(a, c), (a, b), (b, c), (c, c)]
        base = Graph([a, b, c, d], [(a, a), (c, c)])
        changed = Graph([a, b, c, d], [(a, a), (c, c), (d, b)])
        for arm in ("paired", "meeting"):
            tape = simulate(base, demands, True, False, arm)
            self.assertEqual(tape, simulate(changed, demands, True, False, arm))
            solo, = reconstruct([tape])
            self.assertEqual(solo["initial"], [3, 4])
            self.assertEqual(solo["one_edge_delta"], 1)
            self.assertTrue(solo["upper_constructed"])
            pooled, _ = reconstruct([tape, simulate(base, [(a, b)], True, False, arm)])
            for name, (alpha, beta) in PRICES.items():
                step = alpha + beta
                self.assertEqual(solo["prices"][name], Interval(3 * step, 4 * step, 3 * step))
                self.assertEqual(pooled["prices"][name], Interval(3 * step, 3 * step, 3 * step))

    def test_literal_prefix_vectors(self):
        # Two varying vertices and a third optional terminal allow a
        # non-endpoint meeting, self loops, reuse and negative answers.
        arcs = list(product((0, 1), repeat=2)) + [(1, 2)]
        for mask in range(1 << len(arcs)):
            edges = [e for i, e in enumerate(arcs) if mask & (1 << i)]
            graph = Graph(range(3), edges)
            for arm in ("paired", "meeting"):
                tape = simulate(graph, DEMANDS, True, False, arm)
                report, = reconstruct([tape])
                forced = Observed([tape]).graph
                key = True, arm == "meeting"
                for name, (alpha, beta) in PRICES.items():
                    price = Prices(alpha=alpha, beta=beta)
                    actual = brute(graph, False, price)[0][key]
                    b = report["prices"][name]
                    self.assertLessEqual(b.lower, actual)
                    self.assertLessEqual(actual, b.upper)
                    self.assertEqual(b.forced, brute(forced, False, price)[0][key])

    def test_pooled_bounds_against_independent_prefix_vectors(self):
        rng = Random(143)
        for _ in range(64):
            arcs = rng.sample(list(product(range(4), repeat=2)), rng.randint(0, 6))
            graph = Graph(range(4), arcs)
            demands = list(DEMANDS)
            rng.shuffle(demands)
            reports = reconstruct([simulate(graph, demands, True, False, a) for a in ("paired", "meeting")])
            for name, (alpha, beta) in PRICES.items():
                actual = brute(graph, False, Prices(alpha=alpha, beta=beta))[0]
                for meeting, report in zip((False, True), reports, strict=True):
                    b = report["prices"][name]
                    self.assertLessEqual(b.lower, actual[True, meeting])
                    self.assertLessEqual(actual[True, meeting], b.upper)

    def test_all_three_vertex_arrival_bounds(self):
        arcs = list(product(range(3), repeat=2))
        hidden = 0
        for mask in range(512):
            graph = Graph(range(3), [e for i, e in enumerate(arcs) if mask & (1 << i)])
            for arm in ("paired", "meeting"):
                tape = simulate(graph, DEMANDS, True, False, arm)
                seen = Observed([tape])
                for role, adjacency in zip("fr", graph.orient(False), strict=True):
                    for root in range(3):
                        p = seen.profile(role, root)
                        arrivals = complete(root, adjacency, 12).arrivals
                        for target, rank in arrivals.items():
                            if p.first(target) is None:
                                hidden += 1
                                self.assertGreater(rank, p.visible)
                                self.assertLessEqual(seen.lower_arrival(p, target), rank)
                            else:
                                self.assertEqual(p.first(target), rank)
        self.assertGreater(hidden, 0)

    def test_lower_not_attained_by_forced_graph(self):
        graph = Graph(range(4), [(1, 3), (3, 1), (3, 2), (0, 1), (1, 0), (0, 3)])
        pairs = [(1, 1), (2, 3), (2, 0), (1, 2), (1, 0)]
        result, = reconstruct([simulate(graph, pairs, True, False, "meeting")])
        self.assertEqual(result["prices"]["cells"], Interval(4, 5, 5))
        self.assertEqual(result["prices"]["events"], Interval(5, 5, 5))

    def test_insufficient_label_space(self):
        v = (1 << 64) - 1
        tape = simulate(Graph([v], [(v, v)]), [(v, v)], True, False, "paired")
        result, = reconstruct([tape])
        self.assertFalse(result["upper_constructed"])
        self.assertIsNone(result["one_edge_delta"])

    def test_rejects_contradictions_and_free_decisions(self):
        empty = simulate(Graph([1, 2], []), [(1, 2)], True, False, "paired")
        edge = simulate(Graph([1, 2], [(1, 2)]), [(1, 2)], True, False, "paired")
        zero = simulate(Graph([1, 2], []), [(1, 1)], False, False, "paired")
        bad = deepcopy(edge)
        bad["decisions"][0][-1] = False
        for tapes in ([empty, edge], [bad], [zero]):
            with self.assertRaises(ValueError):
                reconstruct(tapes)
