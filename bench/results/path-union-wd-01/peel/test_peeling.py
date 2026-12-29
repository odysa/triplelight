"""Small proofs by exhaustion, independent of the HDT scan and the SPARQL evaluator."""

from itertools import product
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import exhaustive
from peeling import certify, closed_walks, trim


def reachability(vertices, triples):
    answer = set()
    for start in vertices:
        seen = {v for u, _, v in triples if u == start}
        while True:
            more = {v for u, _, v in triples if u in seen} - seen
            if not more:
                break
            seen.update(more)
        if start in seen:
            answer.add(start)
    return answer


def maximal(vertices, triples):
    """Enumerate every valid deletion sequence directly. Recompute the graph at each step."""
    allowed = vertices - ({x for x, _, _ in triples} & {y for _, _, y in triples})
    if not allowed:
        yield [], triples
    for vertex in allowed:
        smaller = {arc for arc in triples if vertex not in (arc[0], arc[2])}
        for order, kept in maximal(vertices - {vertex}, smaller):
            yield [vertex, *order], kept


class Boundary(unittest.TestCase):
    def test_all_deletion_orders(self):
        vertices = set(range(3))
        universe = list(product(vertices, ["p"], vertices))
        for code in range(1 << len(universe)):
            triples = {edge for i, edge in enumerate(universe) if code >> i & 1}
            expected = reachability(vertices, triples)
            order, residual = trim(vertices, triples)
            self.assertEqual(expected, closed_walks(vertices, triples))
            self.assertEqual(expected, closed_walks(vertices, residual))
            self.assertEqual(expected, reachability(vertices, residual))
            self.assertEqual(sum(certify(vertices, triples, order, residual).values()), len(vertices))
            for sequence, final in maximal(vertices, triples):
                self.assertEqual(residual, final)
                certify(vertices, triples, sequence, final)

    def test_color_loss(self):
        red, blue = {(0, "r", 1)}, {(1, "b", 0)}
        self.assertFalse(trim({0, 1}, red)[1] | trim({0, 1}, blue)[1])
        _, union = trim({0, 1}, red | blue)
        self.assertEqual(closed_walks({0, 1}, union), {0, 1})

    def test_parallel_labels(self):
        graph = {(0, "r", 1), (0, "b", 1), (1, "b", 0), (2, "r", 0), (0, "b", 3)}
        vertices = {0, 1, 2, 3}
        order, residual = trim(vertices, graph)
        self.assertEqual(residual, {(0, "r", 1), (0, "b", 1), (1, "b", 0)})
        for invalid in ([2, 2], [3], [1, 2, 3], [2, 3, 0, 1]):
            self.assertRaises(ValueError, certify, vertices, graph, invalid, residual)
        self.assertRaises(ValueError, certify, vertices, graph, order, residual - {(0, "r", 1)})

    def test_bridge(self):
        vertices = set(range(3000))
        graph = {(i, "r", i + 1) for i in range(2999)} | {(0, "r", 0), (2999, "r", 2999)}
        self.assertEqual(trim(vertices, graph), ([], graph))
        self.assertEqual(closed_walks(vertices, graph), {0, 2999})
        self.assertRaises(ValueError, certify, vertices, graph, [1], graph)

    def test_bitplanes(self):
        for bit in range(6):
            mask = exhaustive.bitplane(bit, 64)
            for graph in range(64):
                self.assertEqual(mask >> graph & 1, graph >> bit & 1)
        # An explicit two-label enumeration cross-checks the parallel implementation.
        vertices = {0, 1}
        all_arcs = list(product(vertices, ["r", "b"], vertices))
        larger = split_loss = split_core_loss = 0
        for pattern in range(256):
            arcs = {edge for i, edge in enumerate(all_arcs) if pattern >> i & 1}
            wanted = reachability(vertices, arcs)
            live = vertices - set(trim(vertices, arcs)[0])
            layers = [{e for e in arcs if e[1] == color} for color in ("r", "b")]
            split = set().union(*(reachability(vertices, edges) for edges in layers))
            retained = set().union(*(trim(vertices, edges)[1] for edges in layers))
            larger += wanted != live
            split_loss += split != wanted
            split_core_loss += reachability(vertices, retained) != wanted
        self.assertEqual(exhaustive.graph_family(2, 2),
                         dict(vertices=2, labels=2, graphs=256, strict_superset=larger,
                              split_answers_miss=split_loss, split_cores_miss=split_core_loss,
                              split_cores_rescue=split_loss - split_core_loss))


if __name__ == "__main__":
    unittest.main()
