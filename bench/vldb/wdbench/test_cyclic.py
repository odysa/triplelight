"""Verify the synthetic cyclic ablations, including refusal and signature failures."""
from collections import Counter
from pathlib import Path
import unittest

from check_cyclic import check_boot, matrix, read, verify

ROOT = Path(__file__).resolve().parents[2] / "results" / "vldb-wave80"


class Cyclic(unittest.TestCase):
    def test_complete_matrix(self):
        results = list(matrix(ROOT))
        self.assertEqual(len(results), 12)
        statuses = Counter(row["status"] for _, data, _ in results
                           for block in data["blocks"] for row in block["samples"])
        self.assertEqual(statuses, {"ok": 2184, "memory_limit": 112})

    def check_refusals(self, data, wire=None):
        return verify(data, read(ROOT / "provenance.json"), wire if wire is not None else {},
                      "suffix", "rows", 1, 4)

    def test_boot_and_receipt_bindings(self):
        for field, value in (("boot_sha256", "1" * 64), ("boot_sha256", "bad"),
                             ("report_sha256", "2" * 64)):
            boots = read(ROOT / "boots.json")
            boots["suffix-count-1-1.json"][field] = value
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                check_boot(ROOT, boots)
        del boots["suffix-count-1-1.json"]
        with self.assertRaises(ValueError):
            check_boot(ROOT, boots)

    def test_process_and_query_identity(self):
        for field, value in (("threads", 1), ("runs", 4), ("queries", {}), ("binaries", {})):
            data = read(ROOT / "suffix-rows-1-4.json")
            data[field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.check_refusals(data)

    def test_corrupt_samples(self):
        for index, fields in [(0, {"status": "ok"}), (0, {"id_rows": 0}), (1, {"wall_ns": 1}),
                              (1, {"start": 2}), (1, {"start": True}), (1, {"typed": [1, "0" * 64]}), (1, {"index": 0})]:
            data = read(ROOT / "suffix-rows-1-4.json")
            data["blocks"][-1]["samples"][index].update(fields)
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                self.check_refusals(data)

    def test_inter_run_wire_drift(self):
        data = read(ROOT / "suffix-rows-1-4.json")
        wire = {}
        self.check_refusals(data, wire)
        for block in data["blocks"]:
            for sample in block["samples"]:
                if sample["case"] == "suffix-1-acd":
                    sample["wire_sha256"] = "0" * 64
        with self.assertRaises(ValueError):
            self.check_refusals(data, wire)


if __name__ == "__main__":
    unittest.main()
