"""The projected panel is all-or-nothing, including the private timing probes."""
import json
import unittest

from .index_capture import DIRECTORY
from .index_locality import analyze
from .index_report import audit, verify


class SignIndexProjection(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.header, *cls.rows = audit.lines(DIRECTORY / "runs.jsonl")

    def test_every_flipped_order_and_shape_is_present(self):
        result = verify(self.header, self.rows)
        self.assertEqual((result["attempts"], result["verified"]), (945, 945))
        self.assertEqual((result["audit_attempts"], result["diagnostics_per_cell"]), (63, 14))
        full = result["structure"]["alternating"]
        self.assertEqual(full["minority"]["answers"], 8192)
        self.assertEqual(full["list"]["answers"], 4224)
        self.assertEqual(full["bitmap"]["answers"], 4096)
        self.assertEqual(full["bitmap"]["total"], full["minority"]["total"]-3712)
        with self.assertRaises(ValueError):
            verify(self.header, self.rows[1:])

    def test_reject_changed_index_and_timing_records(self):
        i = next(i for i, row in enumerate(self.rows) if row["arm"] == "bitmap")
        first = self.rows[i]
        for delta in (dict(mark_ns=first["replay_ns"]+1), dict(retention_ns=first["filter_ns"]+1),
                      dict(index_words=0), dict(marked_labels=0), dict(selected_labels=True),
                      dict(peak_reserved_bytes=first["peak_reserved_bytes"]+1)):
            rows = self.rows.copy()
            rows[i] = first | delta
            with self.assertRaises(ValueError):
                verify(self.header, rows)

    def test_failed_attempt_suppresses_the_summary(self):
        rows = self.rows.copy()
        rows[-1] = {k: rows[-1][k] for k in
                    ("id", "arm", "block", "status", "start", "peak_reserved_bytes")}
        rows[-1]["status"] = "timeout"
        result = verify(self.header, rows)
        self.assertEqual(result["failures"], rows[-1:])
        self.assertEqual(result["verified"], 944)
        self.assertNotIn("diagnostic_medians", result)

    def test_locality_requires_complete_ordered_samples_and_canonical_line_classes(self):
        data = json.loads((DIRECTORY / "locality.json").read_bytes())
        first = data["trials"][0]
        sample = first["samples"][0]
        sample[3][0] += 1
        with self.assertRaises(ValueError):
            analyze(data)
        sample[3][0] -= 1
        first["placement"][3][0][0] = 2
        with self.assertRaises(ValueError):
            analyze(data)
