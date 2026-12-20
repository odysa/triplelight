"""Cross-check paired counts, a fully materialized closure and offline costs."""

from itertools import combinations, product
import random
import unittest

from ..oracle.cut import minimum
from ..oracle.graph import Graph, offline
from ..oracle.rectangle import weights
from ..oracle.test_replay import transitive
from .comparator import optimum
from .disjoint import Disjoint
from .product import count_product


def decoys(n, depth, suffix):
    """Number the leaves before and after the hub in both adjacency orders."""
    hub = 2 * n * (depth - 1)
    start = hub + 1
    left, right = range(start, start + n), range(start + n, start + 2 * n)
    edges = []
    for i, (s, t) in enumerate(zip(left, right)):
        edges.extend([(s, hub), (hub, t)])
        for j in range(depth - 1):
            u = 2 * (i * (depth - 1) + j)
            edges.extend([(s, u), (u + 1, t)])
        for j in range(suffix):
            u = start + 2 * n + 2 * (i * suffix + j)
            edges.extend([(s, u), (u + 1, t)])
    graph = Graph(range(start + 2 * n + 2 * n * suffix), edges)
    return graph, weights(left), weights(right)


class DynamicTests(unittest.TestCase):
    def test_every_forbidden_set_during_label_and_degree_changes(self):
        keys = [frozenset(s) for n in range(3) for s in combinations(range(6), n)]
        rng = random.Random(8119)
        index, active = Disjoint(), {}
        for _ in range(4000):
            t = rng.randrange(22)
            if t in active:
                index.remove(t, active.pop(t), t + 1)
            else:
                active[t] = rng.choice(keys)
                index.add(t, active[t], t + 1)
            self.assertEqual(index.mass, sum(u + 1 for u in active))
            for forbidden in keys:
                eligible = {v for v, key in active.items() if forbidden.isdisjoint(key)}
                got = index.disjoint(forbidden)
                if eligible:
                    self.assertIn(got, eligible)
                else:
                    self.assertIsNone(got)

    def test_light_exception_and_last_allowed_heavy(self):
        index = Disjoint()
        for i, label in enumerate([(0, 2), (0, 3), (1, 4), (1, 5), (6, 7)]):
            index.add(i, label, 1)
        self.assertEqual(index.disjoint({0, 1}), 4)
        # The third heavy vertex is allowed, as is its third edge.
        index = Disjoint()
        edges = [(0, 10), (0, 11), (0, 12), (1, 13), (1, 14), (1, 15), (0, 2), (1, 2), (2, 3)]
        for i, label in enumerate(edges):
            index.add(i, label, 1)
        self.assertEqual(index.disjoint({0, 1}), 8)
        index.remove(8, (2, 3), 1)
        self.assertIsNone(index.disjoint({0, 1}))


class ProductTests(unittest.TestCase):
    def check(self, nodes, edges, left, right, plus, inverse, known=True):
        graph = Graph(nodes, edges, known)
        closure = transitive(nodes, edges)
        expected = sum(((t, s) if inverse else (s, t)) in closure
                       or (not plus and s == t and s in graph.nodes)
                       for s in left for t in right)
        a, b = weights(left), weights(right)
        prev = None
        for k in range(3):
            opt = optimum(graph, a, b, plus, inverse, k)
            if prev is not None:
                self.assertLessEqual(opt, prev)
            prev = opt
            for matching in (False, True):
                r = count_product(graph, left, right, k=k, plus=plus, inverse=inverse, matching=matching)
                self.assertEqual(r.count, expected)
                self.assertLessEqual(opt, r.work)
                self.assertLessEqual(r.work, 2 * opt)
                self.assertLessEqual(r.scanned, r.work)
                self.assertLessEqual(r.pivots, r.work + min(len(a), len(b)))
                self.assertLessEqual(r.restored, r.pivots)

    def test_all_three_node_digraphs(self):
        arcs = list(product(range(3), repeat=2))
        for mask in range(512):
            edges = [e for i, e in enumerate(arcs) if mask >> i & 1]
            for plus, inverse in product((False, True), repeat=2):
                self.check(range(4), edges, [0, 1, 2, 1, 4], [3, 0, 2, 4, 2], plus, inverse)
                self.check(range(4), edges, [0, 0], [0, 4], plus, inverse)

    def test_mixed_labels_and_converging_frontiers(self):
        rng = random.Random(8119)
        vertices = range(15)
        for _ in range(1000):
            edges = [e for e in product(vertices, repeat=2) if rng.randrange(8) == 0]
            left = [rng.randrange(6) for _ in range(10)]
            right = [rng.randrange(4, 10) for _ in range(9)]
            self.check(vertices, edges, left, right, bool(rng.getrandbits(1)), bool(rng.getrandbits(1)))

    def test_free_diagonals_and_empty_factors(self):
        for a, b in (([], [0]), ([1], []), ([0, 0, 1], [0, 1, 0, 1])):
            for plus in (False, True):
                self.check([0], [], a, b, plus, True, False)

    def test_bulk_after_a_decisive_pivot_excludes_the_removed_column(self):
        # The first matched pair stops at label 0. One further pivot gives
        # row 8 label 1 on top of 0 and resolves all remaining columns.
        edges = list(product([8, 9, 10], [0, 1])) + [(0, 11), (1, 12), (1, 13)]
        graph = Graph(range(14), edges)
        r = count_product(graph, {8: 2, 9: 3, 10: 4}, {11: 5, 12: 7, 13: 9})
        self.assertEqual((r.matching, r.work, r.pivots, r.restored), (3, 12, 1, 1))
        self.assertEqual((r.count, r.bulk), (189, 189 - 2 * 7))

    def test_decoys_unbounded_gap_and_optimal_matching(self):
        for k in (1, 2):
            for q in (0, 1, 5, 30, 300):
                g, a, b = decoys(5, k, q)
                best = minimum(offline(g, list(product(a, b)), True, False).meeting)
                self.assertEqual(best.cost, 10 * k)
                self.assertEqual(optimum(g, a, b, True, False, k), best.cost)
                self.assertGreaterEqual(optimum(g, a, b, True, False, k - 1), 5 * (q + k + 1))
                r = count_product(g, a, b, k=k)
                self.assertEqual((r.work, r.bulk, r.count), (best.cost, 25, 25))

    def test_mixed_root_depths(self):
        # Shared hub 2 reached at a mix of ranks one and two.
        g = Graph(range(7), [(3, 0), (3, 2), (4, 2), (2, 5), (2, 6), (1, 6)])
        left, right = {3: 1, 4: 3}, {5: 4, 6: 1}
        self.assertEqual(optimum(g, left, right, True, False, 2, max_cells=0), 6)
        self.assertEqual(minimum(offline(g, list(product(left, right)), True, False).meeting).cost, 6)
        self.assertEqual(count_product(g, left, right).count, 20)

    def test_no_dense_product_in_common_hub_reference(self):
        for k in (1, 2):
            g, a, b = decoys(4096, k, 4)
            a, b = dict.fromkeys(a, 8), dict.fromkeys(b, 8)
            opt = optimum(g, a, b, True, False, k, max_events=0, max_cells=0)
            r = count_product(g, a, b, k=k)
            self.assertEqual((opt, r.work), (8192 * k, 8192 * k))
            self.assertEqual((r.pivots, r.restored, r.matching), (0, 0, 4096))
            self.assertEqual((r.bulk, r.count), (1 << 30, 1 << 30))


if __name__ == "__main__":
    unittest.main()
