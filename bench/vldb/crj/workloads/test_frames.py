from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from generate import generate


class FrameCases(unittest.TestCase):
    def test_reachable_rows_and_workload_identity(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            data = generate(root / "a", "frames", [512])
            self.assertEqual(data, generate(root / "b", "frames", [512]))
            cases = {c["family"]: c for c in data["cases"]}
            expected = {"span-empty": 0, "span-miss": 0, "span-meet": 16, "span-inverse": 8,
                        "span-star": 12, "short-direct": 256, "short-strided": 0, "short-ordered": 0,
                        "span-mixed": 16, "span-interleaved": 0, "woven-miss": 0, "woven-hit": 16}
            self.assertEqual({k: c["typed"][0] for k, c in cases.items()}, expected)
            self.assertEqual(cases["span-miss"]["source_degree_sum"], 512)
            self.assertEqual(cases["span-miss"]["target_degree_sum"], 512)
            self.assertEqual(cases["span-interleaved"]["sources"], 2)
            self.assertTrue(all(c["eligible"] for c in cases.values()))
            a, b = cases["short-ordered"], cases["short-strided"]
            self.assertNotEqual(a["query_sha256"], b["query_sha256"])
            self.assertEqual(a["typed"], b["typed"])

    def test_frontier_controls(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            data = generate(root / "a", "frontiers", [512])
            self.assertEqual(data, generate(root / "b", "frontiers", [512]))
            cases = {c["family"]: c for c in data["cases"]}
            expected = {"resume-root": 8, "resume-inverse": 8, "resume-grouped": 8,
                        "scrambled-tail": 0, "scrambled-cycle": 8, "lagging-miss": 0,
                        "lagging-hit": 16, "growth-up": 0, "growth-down": 0}
            self.assertEqual({k: c["typed"][0] for k, c in cases.items()}, expected)
            self.assertEqual(cases["resume-root"]["sources"], 2)
            self.assertEqual(cases["resume-root"]["source_degree_sum"], 513)
            self.assertEqual(cases["resume-root"]["target_degree_sum"], 641)
            self.assertEqual(cases["growth-up"]["source_degree_sum"], 513)
            self.assertEqual(cases["growth-down"]["target_degree_sum"], 1)
            self.assertTrue(all(c["eligible"] for c in cases.values()))
