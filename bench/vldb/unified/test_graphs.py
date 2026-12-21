"""Projection checks require no network and do not sample held-out data."""
import gzip
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, mock

import graphs


class DirectedTests(TestCase):
    def test_hierarchy_respects_stanzas_and_explicit_edges(self):
        source = """
format-version: 1.2
[Term]
id: GO:0000001
is_a: GO:0000002 ! parent
relationship: regulates GO:0000003
[Typedef]
id: regulates
is_a: GO:0000004
[Term]
id: GO:0000002
is_a: GO:0000004
"""
        first, second, third, last = [graphs.GO + f"{i:07}" for i in range(1, 5)]
        self.assertEqual(list(graphs.hierarchy(source.splitlines())), [
            (first, graphs.ISA, second),
            (first, "urn:tl:obo:regulates", third),
            (second, graphs.ISA, last),
        ])

    def test_no_silent_drops(self):
        for stanza in (["is_a: GO:0000002"], ["id: GO:7"],
                       ["id: GO:0000001", "relationship: new GO:0000003"]):
            with self.assertRaises(ValueError):
                list(graphs.hierarchy(["[Term]", *stanza]))
        for line in ("1", "-1 7", "2 3 4", "7 ９", "+2 1", "1.0 2"):
            with self.assertRaises(ValueError):
                list(graphs.pairs([line], "tiny"))

    def test_pin_before_output_and_keep_duplicate_input(self):
        with TemporaryDirectory() as d:
            raw = Path(d) / "data.gz"
            nt = Path(d) / "graph.nt"
            raw.write_bytes(gzip.compress(b"# small\n01 2\n1 2\n2 1\n"))
            with self.assertRaises(ValueError):
                graphs.project("citations", raw, nt)
            self.assertFalse(nt.exists())
            with mock.patch.dict(graphs.SOURCES, {"tiny": ("fixture", graphs.pin(raw))}):
                info = graphs.project("tiny", raw, nt)
                with self.assertRaises(FileExistsError):
                    graphs.project("tiny", raw, nt)
            self.assertEqual(json.loads(json.dumps(info)), info)
            self.assertEqual(info["rows"], 3)
            self.assertEqual(info["nt_sha256"], graphs.pin(nt))
            self.assertEqual(nt.read_text(),
                             "<urn:tl:tiny:1> <urn:tl:tiny:edge> <urn:tl:tiny:2> .\n" * 2 +
                             "<urn:tl:tiny:2> <urn:tl:tiny:edge> <urn:tl:tiny:1> .\n")
