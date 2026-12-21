"""Recover all matrix outcomes and check independent counters, controls and disputed rows."""
from collections import Counter
import unittest

from . import matrix, matrix_arq, matrix_probe, minimal
from .matrix_archive import ROOT, controls, load, results
from ..cardinality.capture import canonical


def report(name):
    return load(ROOT / name)


class Compatibility(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.items = controls()

    def test_scopes(self):
        self.assertEqual(len(self.items), 1092)
        self.assertEqual(len(list(matrix_arq.local())), 24)
        self.assertEqual(sum(1 for key, _, _ in self.items if key.endswith("/count")), 546)
        # An unbound mapping can join a bound right row but has no shared domain for MINUS.
        left = [{}, {"x": "a"}, {"x": "a"}, {"x": "b"}]
        right = [{"x": "c"}, {"x": "a"}]
        self.assertEqual(list(matrix.apply(left, "minus", right)), [{}, {"x": "b"}])
        self.assertEqual(len(list(matrix.apply(left, "optional", right))), 5)
        self.assertEqual(len(list(matrix.apply(left, "join", right))), 4)
        self.assertEqual(len(list(matrix.apply(left, "optional", []))), 4)

    def test_reference(self):
        arq = report("arq.json.gz")["modes"]["arq"]
        switches = report("switches.json.gz")
        self.assertEqual(switches["results"]["default"]["full"], arq)
        self.assertEqual(set(switches["results"]), set(matrix_arq.SETTINGS))
        for entry in switches["results"].values():
            self.assertEqual(entry["alone"]["statuses"], {"match": 24})
        self.assertEqual(arq["statuses"], {"match": 1015, "different": 77})
        self.assertEqual(arq["failed_operations"], {"join": 62, "optional": 15})
        self.assertEqual(arq["failed_projections"], {"bag": 42, "count": 35})
        self.assertEqual(arq["failed_shapes"], {
            "distinct": 4, "distinct-keep": 8, "exists-local": 10, "fill-hole": 19,
            "filter-local": 12, "nested-join": 8, "not-exists-local": 10, "partial-bind": 6})
        columns = dict(results(switches, self.items))
        [(_, expected)] = results(report("oxigraph.json"), self.items)
        self.assertEqual(Counter(v[0] for v in expected.values()), {"match": 1092})
        for name in ("disabled", "index-off", "reference"):
            self.assertEqual(columns[name], expected)

    def test_workers(self):
        old = report("historical.json.gz")
        self.assertEqual(set(old["modes"]), {"ids", "owned", "http"})
        before = dict(results(old, self.items))
        for mode, row in old["modes"].items():
            self.assertEqual(row["statuses"], {"match": 962, "different": 130})
            self.assertEqual(row["failed_projections"], {"bag": 67, "count": 63})
            self.assertEqual(before["http"], before[mode])
        corrected = report("fixed-embedded.json")
        self.assertEqual(set(corrected["modes"]), {"ids", "owned"})
        for _, column in results(corrected, self.items):
            self.assertEqual(Counter(v[0] for v in column.values()), {"match": 1092})

    def test_evidence(self):
        report_data = report("oxigraph.json")["modes"]["oxigraph"]
        with self.assertRaisesRegex(ValueError, "inconsistent summary"):
            matrix_probe.archives(dict(report_data, sequence_sha256="0" * 64), self.items)
        fake = report("arq.json.gz")["modes"]["arq"]
        key, _, answer = next(item for item in self.items if item[0] in fake["failures"])
        fake["failures"][key][2] = answer
        with self.assertRaisesRegex(ValueError, "wrong preserved"):
            matrix_probe.archives(fake, self.items)
        item = self.items[0]
        self.assertEqual(matrix_probe.observe(item, "syntax", None, None), ["syntax", None])
        self.assertEqual(matrix_probe.observe(item, "ok", b"{", None)[0], "invalid_response")
        self.assertEqual(matrix_probe.observe(item, "ok", canonical(item[2]), 999)[0], "invalid_response")

    def test_empty(self):
        items = list(minimal.queries())
        arq = report("empty-arq.json")
        self.assertEqual(canonical(arq["queries"]), canonical(items))
        self.assertEqual(set(arq["trials"]), set(matrix_arq.SETTINGS))
        expected = matrix_probe.archives(report("empty-oxigraph.json")["results"], items)
        self.assertEqual(len(expected), 6)
        self.assertTrue(all(row[0] == "match" for row in expected.values()))
        for name, trial in arq["trials"].items():
            frames = matrix_probe.archives(trial, items)
            if name == "default":
                self.assertEqual(trial["statuses"], {"different": 5, "match": 1})
            else:
                self.assertEqual(frames, expected)
        self.assertEqual(matrix_probe.archives(report("empty-fixed.json")["results"], items), expected)
        previous = matrix_probe.archives(report("empty-historical.json")["results"], items)
        self.assertEqual({k.split("/")[2] for k in previous if previous[k][0] != "match"}, {"duplicate", "optional"})
