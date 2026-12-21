"""Exhaustive syntax boundary checks and witnesses for mandatory keys."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from factor_hdt_bounds import array_floor, bounds, classify, fixed_width
from factor_hdt_capture import Selection


class Bounds(unittest.TestCase):
    def test_relaxed_arrays_have_exact_lengths(self):
        for width in range(1, 14):
            names = [f"x{i+1}" for i in range(width)]
            for n in range(12):
                relaxed = [{key: {"type": "uri", "value": ""} for key in names}] * n
                wire = json.dumps(relaxed, separators=(",", ":")).encode()
                self.assertEqual(len(wire), array_floor(n, names))
                self.assertEqual(len(wire), array_floor(n, names * 2))
                self.assertEqual(fixed_width(n, names), n * (24 + 8 * width))
        self.assertEqual(array_floor(1 << 80, ["x1"]), 1 + 33 * (1 << 80))
        for names in ([], ["?x1"], ["x1\n"], ["x\u2081"]):
            with self.assertRaises(ValueError):
                array_floor(1, names)
        with self.assertRaises(ValueError):
            fixed_width(3, ["x1", "x1"])

    def test_binding_disjunctions_and_caps_are_strict(self):
        query = (b"SELECT * WHERE { ?x1 <urn:a> ?x2 . ?x1 <urn:b> <urn:C> "
                 b"OPTIONAL { ?x1 <urn:c> ?x3 } }")
        item = Selection(query, ("x1", "x2", "x3"), "typed")
        answer = {"status": "ok", "count": 1, "bag_status": "ok"}
        row = {"x1": {"type": "uri", "value": "urn:a"}, "x2": {"type": "literal", "value": "01"}}
        with TemporaryDirectory() as tmp:
            file = Path(tmp) / "bag"
            file.write_text(json.dumps({"results": {"bindings": [row]}}))
            category, counts = bounds(item, answer, file, (1, 65, 48))
            self.assertEqual(category, "no_exclusion")
            self.assertEqual(counts["json_minimum"], 65)
            self.assertEqual(counts["row_buffer_price"], 48)
            self.assertEqual(bounds(item, answer, file, (0, 64, 47))[0], "rows+json+row_buffer")
            self.assertEqual(bounds(item, {"status": "error"}, file, (0, 0, 0))[0], "unavailable")
            row["x3"] = row.pop("x1")
            file.write_text(json.dumps({"results": {"bindings": [row]}}))
            with self.assertRaises(ValueError):
                bounds(item, answer, file, (1, 65, 48))
        self.assertEqual(classify(5, 100, 200, (4, 100, 200)), "rows")
