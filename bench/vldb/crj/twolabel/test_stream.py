"""Degree-preserving graphs realizing two hidden event streams."""

from itertools import product
import unittest

from ..oracle.cut import minimum
from ..oracle.graph import Graph, offline


def hidden_edge(m, role=None, rank=None, *, depth=0):
    width = 2 * m + 1
    u, v = width + 1, 3 * width + 2
    n = 4 * width + 2
    edges = set()

    def low_sink(i):
        return 2 * width + 1 + i

    def swap(x, b, y, d):
        edges.remove((x, b))
        edges.remove((y, d))
        edges.update([(x, d), (y, b)])

    # Source IDs are i < u < u+i, sink IDs low_sink(i) < v < v+i.
    for i in range(1, width + 1):
        edges.update([(u, low_sink(i)), (i, v), (u + i, v + i)])
    if role == "f":
        swap(u, low_sink(rank), width, v)
        for i in range(rank + 1, width + 1):
            swap(u, low_sink(i), u + i, v + i)
    elif role == "r":
        swap(u, low_sink(width), rank, v)
        for i in range(rank + 1, width + 1):
            swap(i, v, u + i, v + i)
    for _ in range(depth):
        edges.update([(n + 1, u), (v, n + 2)])
        n, u, v = n + 2, n + 1, n + 2
    return Graph(range(1, n + 1), list(edges)), (u, v)


def degrees(graph):
    return {v: (len(graph.forward.get(v, ())), len(graph.reverse.get(v, ()))) for v in graph.nodes}


class HiddenEdgeTests(unittest.TestCase):
    def test_identical_degrees_first_difference_and_optima(self):
        for m in range(1, 12):
            for depth in range(1 + max(1, m // 2)):
                null, pair = hidden_edge(m, depth=depth)
                self.assertFalse(offline(null, [pair], True, False).decisions[pair])
                for role, r in product("fr", range(1, m + 1)):
                    actual, key = hidden_edge(m, role, r, depth=depth)
                    self.assertEqual(pair, key)
                    self.assertEqual(degrees(actual), degrees(null))
                    u, v = pair
                    for _ in range(depth):
                        for x in (u, v):
                            self.assertEqual(actual.forward.get(x), null.forward.get(x))
                            self.assertEqual(actual.reverse.get(x), null.reverse.get(x))
                        u, v = null.forward[u][0], null.reverse[v][0]
                    for side, positive, negative, goal in (
                            ("f", actual.forward[u], null.forward[u], v),
                            ("r", actual.reverse[v], null.reverse[v], u)):
                        rank = r if side == role else 2 * m + 1
                        self.assertEqual(positive.index(goal) + 1, rank)
                        self.assertEqual(negative[:rank - 1], positive[:rank - 1])
                    for demand, inverse in ((pair, False), (pair[::-1], True)):
                        full = offline(actual, [demand], True, inverse)
                        self.assertTrue(full.decisions[demand])
                        self.assertEqual(minimum(full.meeting).cost, r + (4 * depth - 1 if depth else 0))
                        if not depth:
                            self.assertEqual(minimum(full.one_sided).cost, r)

    def test_all_null_schedules_to_fourteen_events(self):
        for m in range(1, 8):
            lower = m * (2 * m + 1)
            for order in product("fr", repeat=2 * m):
                length = {"f": 0, "r": 0}
                # Unrevealed ranks cannot finish within this transcript.
                total = 2 * m * (2 * m + 1)
                for pos, side in enumerate(order, 1):
                    length[side] += 1
                    if length[side] <= m:
                        total -= 2 * m + 1 - pos
                self.assertGreaterEqual(total, lower)
                if length["f"] == length["r"]:
                    self.assertEqual(total, lower)


if __name__ == "__main__":
    unittest.main()
