"""Check the closed forms against all returning prefix assignments in small graphs."""
import hashlib
import itertools
import tempfile
import unittest
from pathlib import Path

import closed_counts as cc


def enumerate_witnesses(family, n, k):
    arcs = set(cc.arcs(family, n))
    reachable = set(arcs)
    for _ in range(n):
        reachable |= {(x, z) for x, y in reachable for u, z in arcs if u == y}
    return sum((walk[-1], walk[0]) in reachable and all(e in arcs for e in zip(walk, walk[1:]))
               for walk in itertools.product(range(n), repeat=k + 1))


class ClosedCounts(unittest.TestCase):
    def test_exact_positive_returns_with_independent_private_slots(self):
        for family in cc.FAMILIES:
            for n in (2, 3, 5):
                for k in range(1, 5):
                    with self.subTest(family=family, n=n, k=k):
                        self.assertEqual(cc.witnesses(family, n, k), enumerate_witnesses(family, n, k))

    def test_freeze_graph_queries_and_typed_result(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "one"
            result = cc.generate(folder, [4, 8], [2, 6])
            self.assertEqual(result, cc.generate(Path(tmp) / "two", [4, 8], [2, 6]))
            graph = (folder / "graph.nt").read_bytes()
            self.assertEqual(hashlib.sha256(graph).hexdigest(), result["graph_sha256"])
            self.assertEqual(len(set(graph.splitlines())), result["triples"])
            self.assertEqual(len(result["cases"]), len(cc.FAMILIES) * 4)
            for c in result["cases"]:
                text = (folder / "queries" / (c["id"] + ".rq")).read_bytes()
                self.assertEqual(hashlib.sha256(text).hexdigest(), c["query_sha256"])
                self.assertNotIn(b"\n", text)
                self.assertEqual(c["typed"], c["ordered"])
                self.assertEqual(c["typed"][0], 1)

    def test_fail_before_writing_partial_metadata(self):
        for sizes, links in [([1], [2]), ([3], [0]), ([4], [33]), ([4, 4], [3]), ([1024], [6])]:
            with self.assertRaises(ValueError):
                cc.generate(None, sizes, links)
