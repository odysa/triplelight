"""Synthetic checks of physical cardinalities, duplicate witnesses and IRI decoding."""

import hashlib
import json
import struct
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from packed_oracle import chain, classify, diagonal, rows
from packed_terms import binding, lookup, term_block, typed
from run import ISOLATED_BNODES, check_body


class Index:
    def __init__(self, triples, pos=False):
        data = sorted((p, o, s) if pos else (p, s, o) for s, p, o in triples)
        self.batches = [data[i:i + 2] for i in range(0, len(data), 2)]
        self.blocks = len(self.batches)

    def entry(self, i):
        return self.batches[i][-1]

    def read(self, i):
        return self.batches[i]


class PrefixOracle(unittest.TestCase):
    def test_chain_uses_every_visible_witness(self):
        data = [(1, 3, 7), (1, 3, 8), (2, 3, 7), (3, 3, 9),
                (7, 4, 1), (7, 4, 2), (8, 4, 3), (8, 4, 4), (9, 4, 5),
                (1, 5, 9), (2, 5, 9), (3, 5, 9), (1, 6, 8), (2, 6, 8)]
        pso, pos = Index(data), Index(data, True)
        self.assertEqual(list(rows(pos, 5, 9)), [(1,), (2,), (3,)])
        self.assertEqual(list(rows(pso, 10)), [])
        self.assertEqual(chain(pso, pos, 3, 4, 5, 9, 6, 8),
                         dict(shape="chain", unary_rows=[3, 2], intersection=2, restricted_first=3,
                              unrestricted_rows=7, rows=6))
        self.assertEqual(diagonal(pso, pos, 3, {"x1"})["typed"][0], 0)
        data.append((99, 3, 99))
        with self.assertRaises(ValueError):
            diagonal(Index(data), Index(data, True), 3, {"x1"})

    def test_classify_requires_a_real_chain(self):
        constraints = [(b"?a", b"<p>", b"<x>"), (b"?a", b"<q>", b"<y>")]
        left = (b"?a", b"<s>", b"?b")
        right = (b"?b", b"<t>", b"?c")
        self.assertEqual(classify([right, left, *constraints]), ("chain", (b"<s>", b"<t>", b"<p>",
                                                                          b"<x>", b"<q>", b"<y>")))
        self.assertEqual(classify([*constraints, (b"?b", b"<r>", b"?b")]), ("diagonal", (b"<r>",)))
        self.assertIsNone(classify([right, *constraints]))
        with self.assertRaises(ValueError):
            classify([left, left, *constraints])

    def test_output_blank_labels_do_not_change_the_multiset(self):
        a, b = (1 << 60) + 5, (1 << 60) + 6
        x, y = (2 << 60) + 17, (2 << 60) + 23
        head = ("x3", "x1")
        bag = [(a, x), (b, y), (a, a), (b, x), (a, x)]
        iris = {a: b"<urn:a>", b: b"<urn:b>"}
        result = typed(head, bag, iris)
        self.assertEqual(result, typed(head, [(a, y), (b, x), (a, a), (b, y), (a, y)], iris))
        self.assertNotEqual(result, typed(head, bag[:-1], iris))
        with self.assertRaises(ValueError):
            typed(head, [(x, y)], iris)
        def cell(i):
            if i in iris:
                return dict(type="uri", value=iris[i][1:-1].decode())
            return dict(type="bnode", value=str(i))
        rows = [{k: cell(i) for k, i in zip(head, pair)} for pair in reversed(bag)]
        body = json.dumps({"head": {"vars": head}, "results": {"bindings": rows}}).encode()
        self.assertEqual(check_body(body, set(head), 10, len(bag), ISOLATED_BNODES)["typed"], result)

    def test_dictionary_literal_values_preserve_language_datatype_and_escapes(self):
        i = 3 << 60
        value = binding(i, br'"a\t\u2764"@en-US')
        self.assertEqual(value, {"type": "literal", "value": "a\t❤", "xml:lang": "en-US"})
        self.assertEqual(binding(i, b'"3"^^<urn:type>')["datatype"], "urn:type")
        self.assertNotIn("datatype", binding(i, b'"x"^^<http://www.w3.org/2001/XMLSchema#string>'))
        with self.assertRaises(ValueError):
            binding(i, b'"invalid"@')

    def test_bounded_zstd_literal_frame(self):
        try:
            from compression import zstd
        except ImportError:
            self.skipTest("Python 3.14+ needed for literal frame test")
        ident = (3 << 60) + 1
        raw = b"\1\0" + bytes([129] + [128] * 7 + [48]) + b'\0\3"x"'
        payload = b"\1" + zstd.compress(raw)
        self.assertEqual(term_block(payload, 3), {b'"x"': ident})
        with self.assertRaises(ValueError):
            term_block(payload + payload, 3)

    def test_zstd_iri_frame_requires_valid_kind_and_exact_coverage(self):
        try:
            from compression import zstd
        except ImportError:
            self.skipTest("Python 3.14+ needed for IRI frame test")
        ident = (1 << 60) + 1
        encoded = bytes([129] + [128] * 7 + [16])
        raw = b"\2\0" + encoded + b"\0\3<a>\1\1\2b>"
        payload = b"\1" + zstd.compress(raw)
        self.assertEqual(term_block(payload, 1), {b"<a>": ident, b"<b>": ident + 1})
        for kind in (0, 2, 3, 4):
            with self.assertRaises(ValueError):
                term_block(payload, kind)
        for broken in (payload[:-1], payload + payload[1:], b"\1!?", b"\2" + raw):
            with self.assertRaises(ValueError):
                term_block(broken, 1)
        blank = b"\1\0" + bytes([129] + [128] * 7 + [32]) + b"\0\3_:a"
        self.assertEqual(term_block(b"\0" + blank, 2), {b"_:a": (2 << 60) + 1})
        with self.assertRaisesRegex(ValueError, "compressed term kind"):
            term_block(b"\1" + zstd.compress(blank), 2)

    def test_tagged_iri_dictionary_rejects_partial_and_changed_blocks(self):
        first = (1 << 60) + 1
        encoded = bytes([129] + [128] * 7 + [16])
        payload = b"\0\2\0" + encoded + b"\0\3<a>\1\1\2b>"
        self.assertEqual(term_block(payload, 1), {b"<a>": first, b"<b>": first + 1})
        for truncated in (payload[:-1], payload + b"\0", payload[:3] + b"\200\0" + payload[3:]):
            with self.assertRaises(ValueError):
                term_block(truncated, 1)
        folder = struct.pack("<IQII", 1, 8, len(payload), 8) + struct.pack(">Q", first + 1)
        folder += struct.pack("<I", 3) + b"<b>" + hashlib.sha256(payload).digest()
        magic = b"RDFDID04"
        footer = struct.pack("<Q", len(folder)) + hashlib.sha256(magic + folder).digest()
        data = magic + payload + folder + footer
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "test"
            path.write_bytes(data)
            self.assertEqual(lookup(path, {b"<a>"})[0], {b"<a>": first})
            self.assertEqual(lookup(path, {first + 1}, reverse=True)[0], {first + 1: b"<b>"})
            missing = {b"<0>", b"<aa>", b"<z>"}
            self.assertEqual(lookup(path, missing | {b"<a>"}, allow_absent=True)[0], {b"<a>": first})
            for word in missing:
                with self.assertRaises(ValueError):
                    lookup(path, {word})
            with self.assertRaises(ValueError):
                lookup(path, {first}, reverse=True, allow_absent=True)
            for i in [10, len(data) - 1]:
                broken = bytearray(data)
                broken[i] ^= 1
                path.write_bytes(broken)
                with self.assertRaises(ValueError):
                    lookup(path, {b"<a>"})
                with self.assertRaises(ValueError):
                    lookup(path, missing, allow_absent=True)
