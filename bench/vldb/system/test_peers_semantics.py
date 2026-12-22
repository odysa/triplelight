"""Adversarial path and term cases for the graph-export oracle."""

from collections import Counter
import unittest

from peers_semantics import INTEGER, compare, decode, evaluate, positive


class Endpoints(unittest.TestCase):
    def test_warshall_against_bfs_for_every_three_vertex_relation(self):
        arcs = [(s, t) for s in range(3) for t in range(3)]
        for mask in range(1 << len(arcs)):
            edges = {edge for i, edge in enumerate(arcs) if mask & (1 << i)}
            reachable = positive(edges)
            for s in range(3):
                seen = set()
                queue = [t for a, t in edges if a == s]
                while queue:
                    x = queue.pop()
                    if x not in seen:
                        seen.add(x)
                        queue.extend(t for a, t in edges if a == x)
                self.assertEqual(seen, {t for t in range(3) if reachable(s, t)})

    def test_two_routes_one_pair_and_six_witnesses(self):
        tags = {("s", "urn:" + x, "urn:" + x.upper()) for x in "abc"}
        labels = {("s", "urn:d", "urn:D"), ("t", "urn:d", "urn:D")}
        witnesses = {("s", "urn:left", i) for i in "12"} | {
            ("t", "urn:right", i) for i in "123"
        }
        paths = {("s", "urn:edge", "j"), ("j", "urn:edge", "t"), ("s", "urn:edge", "t")}
        graph = tags | labels | witnesses | paths
        data = evaluate(graph)
        self.assertEqual(data["inverse"], Counter({("s", "s"): 1}))
        self.assertEqual(data["path"], Counter({("s", "t"): 1}))
        self.assertEqual(data["weighted"], Counter({("s", "t"): 6}))
        self.assertEqual(
            evaluate(graph | {("t", "urn:edge", "s")})["path"][("s", "s")], 1
        )

    def test_same_count_different_support(self):
        expected = Counter({("s", "s"): 1, ("s", "t"): 1})
        status, details = compare("path-select", Counter({("s", "t"): 2}), expected)
        self.assertEqual(status, "mismatch")
        self.assertEqual(
            (details["missing_diagonal"], details["excess"], details["deficit"]),
            (1, 1, 1),
        )

    def test_term_coercion_remains_outside_support(self):
        actual = dict(type="literal", value="1", datatype=INTEGER)
        expected = Counter({("a",): 1})
        self.assertEqual(compare("star-count", actual, expected), ("ok", None))
        actual["datatype"] = INTEGER[:-4]
        self.assertEqual(
            compare("star-count", actual, expected)[0], "count_representation"
        )
        actual["value"] = "01"
        self.assertEqual(compare("star-count", actual, expected)[0], "mismatch")

    def test_missing_variable_is_not_an_empty_solution(self):
        with self.assertRaises(ValueError):
            decode(b'{"results":{"bindings":[{}]}}', "path-select")
