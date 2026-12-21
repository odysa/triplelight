"""Replay the archived training receipts without installing the external engine."""
from hashlib import sha256
import gzip
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import check_oxigraph
import fixtures


class TrainingBags(unittest.TestCase):
    def test_archived_answer_bags(self):
        path = Path(__file__).resolve().parents[2] / "results/system-oxigraph-v1/checks.jsonl.gz"
        raw = gzip.decompress(path.read_bytes())
        self.assertEqual(sha256(raw).hexdigest(), "115e2f664dbb39d096c30323471838952d2c0271a2f616f6e50fe78ecb30f937")
        rows = iter(map(json.loads, raw.splitlines()))
        with TemporaryDirectory() as scratch:
            for family in fixtures.TRAIN_FAMILIES:
                for n in check_oxigraph.SIZES:
                    root = Path(scratch) / f"{family}-{n}"
                    meta = fixtures.generate(root, family, n)
                    self.assertEqual(len(meta["cases"]), 9)
                    for case in meta["cases"]:
                        self.assertEqual(next(rows), dict(
                            engine="pyoxigraph", version="0.5.13", family=family, n=n, triples=meta["triples"],
                            graph_sha256=meta["graph_sha256"], query_sha256=case["query_sha256"],
                            id=case["id"], expected=case["typed"], actual=case["typed"], status="ok"))
        self.assertIsNone(next(rows, None))

    def test_corrupt_graph_retains_all_failures(self):
        class UnusedEngine:
            __version__ = "test"

        with TemporaryDirectory() as scratch:
            root = Path(scratch) / "sample"
            meta = fixtures.generate(root, "sparse", 9)
            (root / "graph.nt").write_bytes(b"")
            results = list(check_oxigraph.check(UnusedEngine, root, meta))
            self.assertEqual([record["status"] for record in results], ["load_error"] * 9)
            self.assertEqual([record["reason"] for record in results], ["ValueError"] * 9)


if __name__ == "__main__":
    unittest.main()
