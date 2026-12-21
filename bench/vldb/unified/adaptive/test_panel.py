"""Regression tests for the immutable observations and replay logic."""
import json
import tempfile
import unittest
from pathlib import Path

import panel

ROOT = Path(__file__).resolve().parent / "evidence"


class Ledger(unittest.TestCase):
    def test_baseline_profiles(self):
        data = {}
        for file, starts in [("training-v1", 32), ("generated-v1", 56)]:
            reports = panel.replay(ROOT / f"{file}.jsonl")
            self.assertEqual(sum(r["n"] for r in reports), starts)
            for r in reports:
                data[r["data"], r["arm"]] = r
                self.assertEqual(r["n"], 2)
                self.assertEqual(r["operations"]["fwd"]["n"], 192)
        for ds in ["ontology", "citations", "random"]:
            self.assertEqual(data[ds, "auto"]["bytes"], data[ds, "sparse"]["bytes"])
        for ds in ["dense", "hubs", "repeated"]:
            self.assertEqual(data[ds, "auto"]["bytes"], data[ds, "tiled"]["bytes"])
        self.assertEqual(data["citations", "tiled"]["bytes"], 1314544)
        self.assertEqual(data["ontology", "sparse"]["bytes"], 454363)
        self.assertGreater(data["random", "tiled"]["bytes"], data["random", "auto"]["bytes"])
        self.assertEqual(data["random", "copy"]["replicas"], 0)
        self.assertGreater(data["dense", "copy"]["replicas"], 0)

    def test_digest_and_byte_accounting_reject_mutation(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "edited"
            for position, field in [(0, "replicas"), (2, "hash")]:
                lines = (ROOT / "training-v1.jsonl").read_text().splitlines()
                row = json.loads(lines[2])
                row["events"][position][field] += 1
                lines[2] = json.dumps(row)
                path.write_text("\n".join(lines))
                with self.assertRaises(ValueError):
                    panel.replay(path)


if __name__ == "__main__":
    unittest.main()
