"""Checks for lexical preservation, successor order and the sufficient YAGO projection."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from route_typed import Literal, XSD, choose, collect, term


class TypedSupport(unittest.TestCase):
    def test_lexical_terms(self):
        self.assertEqual(term(br'<http://example/\u00F6>'), "http://example/ö")
        self.assertEqual(term(br'"001"^^<http://www.w3.org/2001/XMLSchema#integer>'), Literal("001", XSD + "integer"))
        self.assertEqual(term(br'"A\n\"B\" \U0001F680"@en'), Literal('A\n"B" 🚀', XSD + "string", "en"))
        with self.assertRaises(ValueError):
            term(b"_:blank")

    def test_order_under_native_kinds(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "graph.nt"
            rows = [b'<s> <p> "abc" .\n', b'<s> <q> <z> .\n', b'<s> <r> <a> .\n']
            rows += [f"<s{i}> <p> <v> .\n".encode() for i in range(21)]
            path.write_bytes(b"".join(rows))
            items = list(choose(path, len(rows)))
        self.assertEqual([keys[-1] for _, _, keys in items[1:6:2]], [b"<a>", b'"abc"', b"<z>"])
        self.assertEqual(sum(keys is None for _, _, keys in items), 21)

    def test_third_pattern_and_only_matching_rows(self):
        graph = [b"<s> <p> <o> .\n", b"<b> <p> <o> .\n", b"<s> <q> <t> .\n",
                 b"<s> <q> <a> .\n", b"<b> <q> <c> .\n", b"<s> <r> <z> .\n"]
        with TemporaryDirectory() as folder:
            path = Path(folder) / "graph.nt"
            path.write_bytes(b"".join(graph))
            rows, left, right, third = collect(path, [(0, "next", (b"<s>", b"<p>", b"<o>", b"<t>"))])
        self.assertEqual(rows, graph[:-1])
        self.assertEqual(left[b"<p>", b"<o>"], {b"<s>", b"<b>"})
        self.assertEqual(right[b"<s>", b"<t>"], {b"<q>"})
        self.assertEqual(third[b"<s>", b"<q>"], [b"<t>", b"<a>"])
        self.assertEqual(third[b"<b>", b"<q>"], [b"<c>"])
