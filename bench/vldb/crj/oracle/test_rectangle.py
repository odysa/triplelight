"""Independent expanded-demand checks of both rectangle operators."""
from itertools import product
import random
import unittest

from .cut import Certificate, FREE, minimum
from .graph import Graph, complete, offline
from .rectangle import rectangle
from .rectangle_cut import minimum_rectangle
from .test_replay import transitive


def expanded(graph, left, right, plus, inverse, labels):
    cells = list(product(set(left), set(right)))
    endpoints = set(left) | set(right)
    forward, reverse = graph.orient(inverse)
    flat = offline(graph, cells, plus, inverse)
    if not labels:
        return flat.one_sided

    def label(v, adjacency):
        walk = complete(v, adjacency, 10000)
        return min(((k, w) for w, k in walk.arrivals.items() if w not in endpoints), default=None)

    demands = {}
    for (s, t), cert in flat.one_sided.items():
        a, b = label(s, forward), label(t, reverse)
        if cert != FREE and a and b and a[1] == b[1]:
            cert = Certificate.witnesses(cert.points[-1][0], cert.points[0][1], [(a[0], b[0])])
        demands[s, t] = cert
    return demands


class RectangleTests(unittest.TestCase):
    def check(self, nodes, edges, left, right, plus, inverse, known=True):
        graph = Graph(nodes, edges, known)
        closure = transitive(nodes, edges)
        expected = [(i, j) for i, s in enumerate(left) for j, t in enumerate(right)
                    if ((t, s) if inverse else (s, t)) in closure or (not plus and s == t and s in graph.nodes)]
        raw = rectangle(graph, left, right, plus=plus, inverse=inverse)
        self.assertEqual(raw.ordered, expected)
        for labels in (False, True):
            result = rectangle(graph, left, right, plus=plus, inverse=inverse, count_only=True, labels=labels)
            self.assertEqual(result.count, len(expected))
            self.assertIsNone(result.ordered)
            if not labels:
                self.assertEqual(result.work, raw.work)
            flat = expanded(graph, left, right, plus, inverse, labels)
            answer = minimum_rectangle(graph, left, right, plus=plus, inverse=inverse, labels=labels)
            answer.check(flat)
            self.assertEqual(answer.cost, minimum(flat).cost)
            self.assertLessEqual(answer.cost, result.work)
            self.assertLessEqual(result.work, 2 * answer.cost)
            self.assertLessEqual(result.inspected, result.work + min(len(set(left)), len(set(right))))
            self.assertLessEqual(result.scanned, result.work)
            if labels:
                matched = rectangle(graph, left, right, plus=plus, inverse=inverse,
                                    count_only=True, labels=True, matching=True)
                self.assertEqual(matched.count, len(expected))
                self.assertLessEqual(answer.cost, matched.work)
                self.assertLessEqual(matched.work, 2 * answer.cost)
                self.assertLessEqual(matched.inspected, matched.work + min(len(set(left)), len(set(right))))
                self.assertLessEqual(matched.scanned, matched.work)

    def test_every_directed_three_node_graph(self):
        arcs = list(product(range(3), repeat=2))
        for mask in range(512):
            edges = [edge for j, edge in enumerate(arcs) if mask >> j & 1]
            for plus, inverse in product((False, True), repeat=2):
                self.check(range(4), edges, [2, 0, 2, 1, 4], [1, 2, 1, 3, 0, 4], plus, inverse)
                self.check(range(4), edges, [0, 0, 3], [1, 1, 4], plus, inverse)

    def test_mixed_labels_and_overlapping_walks(self):
        rng = random.Random(8821)
        for _ in range(250):
            vertices = range(11)
            edges = [pair for pair in product(vertices, repeat=2) if rng.randrange(7) == 0]
            left = [rng.randrange(4) for _ in range(7)]
            right = [rng.randrange(2, 8) for _ in range(9)]
            self.check(vertices, edges, left, right, bool(rng.getrandbits(1)), bool(rng.getrandbits(1)))

    def test_empty_free_and_duplicates(self):
        self.check([], [], [], [1], True, False)
        self.check([], [], [1], [], False, False)
        self.check([0], [], [0, 0, 1], [0, 1, 0, 1], False, False, known=False)
        self.check(range(18), [(0, v) for v in range(10, 18)] + [(3, 7), (2, 8), (1, 9)],
                   [0, 3, 2, 0, 1, 3], [7, 8, 7, 9], True, False)

    def test_hub_count_and_optimum_need_no_pair_matrix(self):
        n = 4096
        graph = Graph(range(2 * n + 1), [(s, 0) for s in range(1, n + 1)]
                      + [(0, t) for t in range(n + 1, 2 * n + 1)])
        left = {s: 10**9 for s in range(1, n + 1)}
        right = {t: 10**9 for t in range(n + 1, 2 * n + 1)}
        result = rectangle(graph, left, right, count_only=True, labels=True)
        optimum = minimum_rectangle(graph, left, right, labels=True, max_events=0)
        self.assertEqual(optimum.cost, 2 * n)
        self.assertEqual(result.work, 4 * n - 2)
        self.assertEqual(result.count, n * n * 10**18)
        self.assertEqual(result.bulk, (n - 1) ** 2 * 10**18)
        self.assertEqual(result.inspected, 2 * n - 1)
        matched = rectangle(graph, left, right, count_only=True, labels=True, matching=True)
        self.assertEqual((matched.work, matched.probes, matched.inspected), (2 * n, n, 0))
        self.assertEqual(matched.bulk, result.count)
        self.assertEqual(matched.count, result.count)

    def test_first_arrivals_can_choose_distinct_labels(self):
        graph = Graph(range(10), [(s, s % 2) for s in range(2, 6)] + [(t % 2, t) for t in range(6, 10)])
        result = rectangle(graph, range(2, 6), range(6, 10), count_only=True, labels=True, matching=True)
        self.assertEqual(result.count, 8)
        self.assertGreater(result.bulk, 0)
        self.check(range(10), [(s, s % 2) for s in range(2, 6)] + [(t % 2, t) for t in range(6, 10)],
                   range(2, 6), range(6, 10), True, False)

    def test_negative_rectangle_has_no_dense_complement(self):
        n = 1024
        graph = Graph(range(2 * n), [])
        left, right = range(n), range(n, 2 * n)
        result = rectangle(graph, left, right, count_only=True)
        optimum = minimum_rectangle(graph, left, right)
        self.assertEqual((result.count, result.inspected, result.work, optimum.cost), (0, n, 2 * n, n))

    def test_first_exterior_can_miss_an_arbitrarily_cheaper_meeting(self):
        # Order each private dead end before the common hub.
        for k in (0, 1, 32):
            edges = [(3, 0), (1, 4), (3, 2), (2, 4)]
            edges.extend((3, 5 + j) for j in range(k))
            edges.extend((5 + k + j, 4) for j in range(k))
            graph = Graph(range(2 * k + 5), edges)
            answer = minimum_rectangle(graph, [3], [4], labels=True)
            full = minimum(offline(graph, [(3, 4)], True, False).meeting)
            result = rectangle(graph, [3], [4], count_only=True, labels=True, matching=True)
            self.assertEqual((result.work, answer.cost, full.cost), (2 * (k + 5), k + 5, 4))

    def test_raw_output_requires_occurrences(self):
        with self.assertRaisesRegex(ValueError, "occurrence"):
            rectangle(Graph([], []), {1: 2}, [2])
        with self.assertRaisesRegex(ValueError, "positive"):
            rectangle(Graph([], []), {1: 0}, [2], count_only=True)
