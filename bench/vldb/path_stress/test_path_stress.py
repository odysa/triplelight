"""Run with python3 -m unittest discover -s bench/vldb/path_stress."""
import hashlib
import io
from pathlib import Path
import tempfile
import unittest

from run import check, graph, queries, reachable


class PathStress(unittest.TestCase):
    def test_positive_walk_returns_to_origin_only_through_a_cycle(self):
        edges = {1: {2, 3}, 2: {3}, 3: {2}}
        self.assertEqual(reachable(edges, 1, "+"), {2, 3})
        self.assertEqual(reachable(edges, 2, "+"), {2, 3})
        self.assertEqual(reachable(edges, 2, "?"), {2, 3})
        self.assertEqual(reachable(edges, 4, "*"), {4})
        self.assertEqual(reachable(edges, 4, "+"), set())

    def test_generator_degrees_and_oracle_failure(self):
        data = io.BytesIO()
        sha, parents, children, categories, rare = graph(data, 100)
        self.assertEqual(sha, hashlib.sha256(data.getvalue()).hexdigest())
        self.assertEqual(sum(categories.values()), 120)
        self.assertEqual(sum(rare.values()), 1)
        triples = data.getvalue().splitlines()
        self.assertEqual(len(triples), len(set(triples)))
        with tempfile.TemporaryDirectory() as tmp:
            suite = Path(tmp) / "queries"
            expected = queries(suite, parents, children, categories, rare)
            self.assertEqual(set(expected), {p.stem for p in suite.glob("*.rq")})
            joined = queries(Path(tmp) / "joined", parents, children, categories, rare, joined_items=100)
            self.assertEqual(joined["joined-merge"], expected["fan"])
            self.assertEqual(joined["joined-scan"], expected["fan"])
            self.assertEqual(joined["joined-subject"][0], 0)
            samples = {k: {"answer": v} for k, v in expected.items()}
            check(expected, samples)
            samples["chain"] = {"answer": expected["fan"]}
            with self.assertRaisesRegex(ValueError, "chain"):
                check(expected, samples)


if __name__ == "__main__":
    unittest.main()
