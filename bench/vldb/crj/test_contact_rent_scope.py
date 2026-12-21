"""Independent raw-prefix comparisons and capacity checks for the work trigger."""

from collections import defaultdict, deque
from itertools import product
from random import Random
import unittest

from contact_rent_scope import orient, potential


def prefixes(graph, root, goal):
    labels = []
    todo = deque([root])
    seen = {root}
    while todo:
        for v in sorted(graph[todo.popleft()]):
            if v == goal:
                return labels
            labels.append(v)
            if v not in seen:
                seen.add(v)
                todo.append(v)
    return labels


def explicit(edges, n):
    forward, reverse = defaultdict(set), defaultdict(set)
    for i, j in edges:
        forward[i].add(j)
        reverse[j].add(i)
    cells = set()
    for s, t in product(range(n), repeat=2):
        x, y = prefixes(forward, s, t), prefixes(reverse, t, s)
        if x and y and x[0] != y[0] and not set(x).isdisjoint(y):
            cells.add((s, t))
    return cells


def feasible(edges, n, cap):
    # For a fixed set of rows, include exactly the columns with positive
    # surplus over capacity. This maximizes |edges|-cap*|vertices|.
    for mask in range(1 << n):
        load = [0] * n
        for s, t in edges:
            if mask & (1 << s):
                load[t] += 1
        if sum(max(0, k - cap) for k in load) > cap * mask.bit_count():
            return False
    return True


class ScopeTests(unittest.TestCase):
    def test_all_three_vertex_relations_including_loops(self):
        pairs = list(product(range(3), repeat=2))
        for mask in range(1 << len(pairs)):
            edges = [key for k, key in enumerate(pairs) if mask & (1 << k)]
            graph = defaultdict(set)
            for s, t in edges:
                graph[s].add(t)
            self.assertEqual(set(potential(graph)), explicit(edges, 3))
            self.assertEqual(orient(edges, 1)["excluded"], feasible(edges, 3, 1))

    def test_density_equality_and_obstructions(self):
        boundary = list(product(range(4), repeat=2))
        self.assertTrue(orient(boundary)["excluded"])
        self.assertFalse(orient(boundary + [(s, 4) for s in range(4)])["excluded"])
        rng = Random(2281)
        for n in range(5, 9):
            for _ in range(64):
                pairs = list(product(range(n), repeat=2))
                edges = rng.sample(pairs, rng.randrange(len(pairs) + 1))
                self.assertEqual(orient(edges)["excluded"], feasible(edges, n, 2))
                graph = defaultdict(set)
                for s, t in edges:
                    graph[s].add(t)
                self.assertEqual(set(potential(graph)), explicit(edges, n))


if __name__ == "__main__":
    unittest.main()
