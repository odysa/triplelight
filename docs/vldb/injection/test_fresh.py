"""Freshness affects the number of distinct terms even when a join repeats the same mapping."""
import unittest

from . import fresh_probe, fresh_terms, matrix, matrix_probe
from .matrix_archive import load
from ..cardinality.capture import canonical
from prepare import digest

ROOT = matrix_probe.PLAN.parent.parent / "fresh"


class Fresh(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.items = list(fresh_terms.queries())
        cls.expected = load(ROOT / "diagnostic.json")

    def test_controls(self):
        self.assertEqual(len(self.items), 48)
        self.assertEqual(len({q for _, q, _ in self.items}), 48)
        self.assertEqual(canonical(self.items), canonical(self.expected["queries"]))
        self.assertEqual(self.expected["queries_sha256"], fresh_probe.PIN)
        self.assertEqual(digest(canonical(self.items)), fresh_probe.PIN)
        rows = self.expected["results"]
        for name in ("index-off", "disabled", "reference"):
            self.assertEqual(rows[name]["statuses"], {"match": 48})
        self.assertEqual(rows["default"]["statuses"], {"match": 36, "different": 12})
        self.assertEqual(rows["default"]["failed_operations"], {"optional": 12})
        self.assertEqual(set(rows["oxigraph"]["failures"]),
                         {"label/control/flat/count", "label/join/two/count", "label/optional/two/count"})
        for summary in rows.values():
            self.assertEqual(len(matrix_probe.archives(summary, self.items)), 48)

    def test_first(self):
        first = load(ROOT / "first-eight.json")
        self.assertEqual(len(first), 8)
        repeated = self.expected["results"]["native1"]["failures"]
        texts = {q: k for k, q, _ in self.items}
        for q, (status, observed) in first.items():
            self.assertEqual(status, "ok")
            self.assertEqual(repeated[texts[q]][2], observed)
            self.assertEqual(observed["results"]["bindings"][0]["n"]["value"], "2")

    def test_old_modes(self):
        disk = load(ROOT / "historical-disk.json")
        self.assertEqual(disk["queries_sha256"], fresh_probe.PIN)
        self.assertEqual(disk["graph_sha256"], digest(matrix.GRAPH_BYTES))
        self.assertEqual(disk["engine"]["binaries"]["triplelight"], self.expected["binaries"]["native0"])
        self.assertEqual(set(disk["results"]), {"ids", "owned", "http"})
        control = self.expected["results"]["native0"]
        self.assertEqual(control["statuses"], {"match": 20, "different": 28})
        self.assertEqual(control["failed_operations"], {"join": 12, "optional": 16})
        self.assertEqual(control["failed_shapes"], {"duplicate": 8, "distinct": 8, "project": 4, "two": 8})
        self.assertEqual(control, self.expected["results"]["native1"])
        for summary in disk["results"].values():
            self.assertEqual(summary, control)

    def test_structural_release(self):
        disk = load(ROOT / "structural.json")
        old = load(ROOT / "historical-disk.json")
        self.assertEqual(disk["queries_sha256"], fresh_probe.PIN)
        self.assertEqual(disk["graph_sha256"], old["graph_sha256"])
        self.assertEqual(disk["engine"]["revision"], "21b20ce9b388f4c7cdcbf27126a7e0c0274c3597")
        self.assertNotEqual(disk["engine"]["binaries"], old["engine"]["binaries"])
        self.assertEqual(disk["results"], old["results"])

    def test_fresh_evaluation_scope(self):
        disk = load(ROOT / "volatile.json")
        full = load(ROOT.parent / "integrated/volatile-matrix.json")
        self.assertEqual(disk["queries_sha256"], fresh_probe.PIN)
        self.assertEqual(disk["graph_sha256"], digest(matrix.GRAPH_BYTES))
        self.assertEqual(disk["engine"], full["controls"])
        self.assertEqual(disk["engine"]["revision"], "474dde0c41a6da0a47fcd615e8b4559ccaf54444")
        self.assertEqual(set(disk["results"]), {"http", "ids", "owned"})
        reference = self.expected["results"]["reference"]
        for summary in disk["results"].values():
            self.assertEqual(summary, reference)
            self.assertEqual(len(matrix_probe.archives(summary, self.items)), 48)
