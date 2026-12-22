"""Check independent bounds and tampered inventory comparison receipts."""
import json
from pathlib import Path
import tempfile
import unittest

from inventory_check import ARCHIVE, audit, census, material, predicted, tapes


class InventoryTest(unittest.TestCase):
    def summary(self, graph):
        rows = material(graph, None)
        return census(rows, tapes(rows))

    def test_one_extra_requested_word_declines_before_reservation(self):
        exact = predicted(self.summary("exact"), "mixed")
        overflow = predicted(self.summary("overflow"), "mixed")
        self.assertEqual(exact["requested_words"] + 1, overflow["requested_words"])
        self.assertEqual(exact["bitmap_bytes"], 6*exact["labels"])
        self.assertEqual(overflow["bitmap_bytes"], 0)
        self.assertEqual(overflow["sorted"], exact["labels"])
        self.assertEqual(exact["peak_arrays"], overflow["peak_arrays"] + 24)

    def test_exact_and_partial_fallback_have_different_sorted_residuals(self):
        sparse = self.summary("sparse")
        mixed = self.summary("mixed")
        self.assertEqual(predicted(sparse, "mixed")["requested_words"], 1 << 58)
        self.assertEqual(predicted(sparse, "mixed")["sorted"], 96)
        self.assertEqual(predicted(mixed, "bitmap")["sorted"], 8206)
        partial = predicted(mixed, "mixed")
        self.assertEqual(partial["selected_tags"], 0x8001)
        self.assertEqual(partial["sorted"], 14)
        self.assertEqual(partial["bitmap_bytes"], 1024)

    def test_boundary_metadata_survives_raw_repetition(self):
        for graph, method in (("strict","strict"), ("adjacent","ordered")):
            state = self.summary(graph)
            self.assertGreater(state["rows"], state["n"])
            self.assertEqual(state["pairs"], 4112)
            self.assertEqual(predicted(state, "ordered")["method"], method)
            self.assertEqual(predicted(state, "ordered")["sorted"], 0)

    def test_tampered_capacity_or_builder_receipt_is_rejected(self):
        source = (ARCHIVE/"sparse.jsonl").read_text()
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            for field in ("peak_arrays", "sorted", "selected_tags"):
                rows = [json.loads(line) for line in source.splitlines()]
                rows[-1]["receipt"]["inventory"][field] += 1
                (out/"sparse.jsonl").write_text("".join(json.dumps(row)+"\n" for row in rows))
                with self.assertRaises(ValueError):
                    audit("sparse", out, None)
            (out/"sparse.jsonl").write_text(source.replace('"action":"compare"', '"action":"build"', 1))
            with self.assertRaises(ValueError):
                audit("sparse", out, None)


if __name__ == "__main__":
    unittest.main()
