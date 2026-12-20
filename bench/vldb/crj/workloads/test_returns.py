"""Self-return truth is computed independently from all-pairs search."""
import tempfile
import unittest
from pathlib import Path

import returns


class ReturnProduct(unittest.TestCase):
    def test_return_shapes_and_bag_counts(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "inputs"
            meta = returns.generate(base, [7])
            got = {c["family"]: c["typed"][0] for c in meta["cases"]}
            self.assertEqual(got, {"ring": 7, "inverse": 7, "bag": 22, "line": 0, "endpoint": 0,
                                   "missing": 0, "identity": 3, "lollipop": 4, "branch": 2, "loops": 7})
            self.assertEqual(len({c["query_sha256"] for c in meta["cases"]}), 10)
            self.assertEqual((base / "graph.nt").read_bytes().count(b"\n"), meta["triples"])
            self.assertEqual(meta, returns.generate(Path(tmp) / "other", [7]))

    def test_odd_sizes_only(self):
        for sizes in ([], [7, 7], [2], [3], [8]):
            with self.assertRaises(ValueError):
                returns.generate(None, sizes)
