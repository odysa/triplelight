"""Integration checks for exporting runner inputs from the hash-pinned private checkout."""

from pathlib import Path
import os
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from bench.vldb.wdbench import gap_reference as exporter


@unittest.skipUnless(os.environ.get("WDBENCH"), "requires the pinned Queries/ checkout")
class Reference(unittest.TestCase):
    def setUp(self):
        self.source = Path(os.environ["WDBENCH"])

    def test_runner_rejects_mixed_protocols_and_changed_queries(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "answers.json"
            count, sha = exporter.export(self.source, path)
            self.assertEqual(count, 1220)
            self.assertEqual(sha, "d8c690f22478e391bc67f5b547ab1193c2b60f3628074ef606514c6e80c21489")
            standard = exporter.parse(path.read_bytes())
            self.assertNotIn("c2rpqs/526", standard["answers"])
            self.assertEqual(standard["answers"]["multiple_bgps/139"][0], 0)
            isolated, receipt = exporter.build(self.source, isolated=True)
            self.assertEqual(len(isolated["answers"]), 1221)
            self.assertEqual(isolated["answers"]["c2rpqs/526"][0], 1193507)
            self.assertEqual(
                exporter.digest(exporter.encoded(isolated)),
                "00d7e4d496a677be0592c1ab39d576f31f7c72550eedb2e47036547e6f455265",
            )
            with self.assertRaisesRegex(ValueError, "blank-node protocol"):
                exporter.run.reference(path, receipt)
            receipt.pop("blank_node_check")
            receipt["query_sha256"]["multiple_bgps/139"] = "0" * 64
            with self.assertRaisesRegex(ValueError, "invalid reference"):
                exporter.run.reference(path, receipt)
            with self.assertRaises(FileExistsError):
                exporter.export(self.source, path)

    def test_mapped_graph_is_compulsory(self):
        graph = exporter.run.graph(False)
        with patch.object(exporter.run, "graph", return_value=dict(graph, mapping_sha256="0" * 64)):
            with self.assertRaisesRegex(ValueError, "mapped graph"):
                exporter.build(self.source)
