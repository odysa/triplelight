"""Cross-check the partitioned label index with explicitly expanded certificates."""
from itertools import product
import random
import unittest

from ..oracle.cut import Certificate, FREE, minimum
from ..oracle.graph import Graph, complete, offline
from ..oracle.test_replay import transitive
from .anchor_family import outcome, split
from .comparator import optimum
from .product import count_product


def expanded(graph, left, right, plus, inverse, k, anchor):
    endpoints = left.keys() | right.keys()
    flat = offline(graph, product(left, right), plus, inverse)
    forward, reverse = graph.orient(inverse)

    def allowed(root, edges):
        arrivals = complete(root, edges, 10_000).arrivals
        first = sorted(arrivals.keys() - endpoints, key=arrivals.get)[:k]
        return {v: arrivals[v] for v in (*first, anchor) if v in arrivals}

    costs = {}
    for (s, t), cert in flat.one_sided.items():
        if cert != FREE:
            a = allowed(s, forward)
            b = allowed(t, reverse)
            hits = [(a[v], b[v]) for v in a.keys() & b.keys() if v not in (s, t)]
            cert = Certificate.witnesses(cert.points[-1][0], cert.points[0][1], hits)
        costs[s, t] = cert
    return minimum(costs).cost


class MarkedProduct(unittest.TestCase):
    def check(self, nodes, edges, left, right, plus, inverse, anchor, known=True):
        graph = Graph(nodes, edges, known)
        closure = transitive(nodes, edges)
        answer = sum(left[s] * right[t] for s in left for t in right
                     if ((t, s) if inverse else (s, t)) in closure or
                     (not plus and s == t and s in graph.nodes))
        for k in (0, 1, 2):
            options = dict(k=k, plus=plus, inverse=inverse, anchor=anchor)
            best = optimum(graph, left, right, **options)
            self.assertEqual(best, expanded(graph, left, right, **options))
            for match in (False, True):
                replay = count_product(graph, left, right, matching=match, **options)
                self.assertEqual(replay.count, answer)
                self.assertLessEqual(best, replay.work)
                self.assertLessEqual(replay.work, 2 * best)
                self.assertLessEqual(replay.restored, replay.pivots)
                self.assertLessEqual(replay.scanned, replay.work)

    def test_every_three_node_graph(self):
        arcs = list(product(range(3), repeat=2))
        for mask in range(512):
            edges = [pair for j, pair in enumerate(arcs) if (mask >> j) & 1]
            for plus, inverse in product((False, True), repeat=2):
                self.check(range(4), edges, {0: 2, 3: 4}, {1: 7, 3: 1, 4: 5}, plus, inverse, 2)

    def test_endpoint_or_interior_marker_both_orientations(self):
        rng = random.Random(7)
        for _ in range(300):
            nodes = range(12)
            edges = [pair for pair in product(nodes, repeat=2) if rng.randrange(7) == 0]
            left = {rng.randrange(6): rng.randrange(1, 20) for _ in range(10)}
            right = {rng.randrange(3, 8): rng.randrange(1, 20) for _ in range(10)}
            self.check(nodes, edges, left, right, bool(rng.getrandbits(1)),
                       bool(rng.getrandbits(1)), rng.randrange(13))

    def test_empty_invalid_and_missing(self):
        self.check([0], [], {}, {0: 4}, False, False, 0)
        self.check([0], [], {0: 5, 1: 9}, {0: 7, 1: 2}, False, True, 0, known=False)
        for bad in (True, -1, 1 << 64):
            with self.assertRaises(ValueError):
                count_product(Graph([], []), {}, {}, anchor=bad)
            with self.assertRaises(ValueError):
                optimum(Graph([], []), {}, {}, True, False, 2, anchor=bad)

    def test_complementary_meetings(self):
        for k in (1, 2):
            for n in (2, 5, 8):
                trial = outcome(n, k)
                self.assertEqual(trial["ablations"]["both"]["cost"], (k + 4) * n)
        graph, left, right, marker = split(3, 2)
        self.assertEqual(count_product(graph, left, right, k=1, anchor=marker).count, 18)


if __name__ == "__main__":
    unittest.main()
