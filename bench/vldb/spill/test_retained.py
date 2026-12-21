"""Guard the file-length boundary and all observed outcome fields."""
import unittest

from .packed import ROOT
from .retained import files, predict
from .retained_report import COLUMNS, check, extract


class RetainedIndex(unittest.TestCase):
    def setUp(self):
        self.text = (ROOT / "retained.tsv").read_text()
        self.lines = self.text.splitlines()

    def test_file_boundary_and_failure_ladder(self):
        self.assertEqual(files("equal", True)[1], 513*24)
        self.assertEqual(files("over", True)[1], 513*24 + 24)
        self.assertEqual(predict("equal", "wire_gate", 33168)[-3:], (1, 0, 513*24))
        self.assertEqual(predict("over", "wire_gate", 33168)[-3:], (0, 1, 0))
        self.assertEqual(predict("equal", "wire_gate", 33167)[0], "limit")
        self.assertEqual(predict("equal", "wire_gate", 33168)[0], "ok")
        result = check(self.text)
        self.assertEqual(result["wire_gate"]["ok"], 42)
        self.assertEqual([result[x]["ok"] for x in ("raw", "raw_gate", "wire")], [22]*3)

    def test_complete_cross_product_and_capture(self):
        self.assertEqual(len(self.lines), 289)
        log = "\n".join("... retained-check " + line.replace("\t", " ") for line in self.lines[1:])
        self.assertEqual(extract(log) + "\n", self.text)
        for text in (self.text + self.lines[-1], "\n".join(self.lines[:-1])):
            with self.assertRaises(ValueError):
                check(text)

    def test_all_fields_are_checked_on_selected_refusal_and_fallback(self):
        for prefix in ("equal\twire_gate\t1\t33167", "over\twire_gate\t1\t33168"):
            line = next(t for t in self.lines if t.startswith(prefix + "\t"))
            fields = line.split("\t")
            for i, name in enumerate(COLUMNS):
                changed = fields.copy()
                changed[i] = changed[i] + "*"
                with self.subTest(row=prefix, field=name), self.assertRaises(ValueError):
                    check(self.text.replace(line, "\t".join(changed)))
