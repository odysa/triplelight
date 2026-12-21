from io import BytesIO
from types import SimpleNamespace
import unittest

from ordinal_check import combine, expand, read_bag


class OrdinalCheck(unittest.TestCase):
    def test_closed_support_and_alternatives_have_opposite_duplicate_rules(self):
        row = b"H x\nR 1\nD 1 urn:a\nE 1\n"
        repeated = b"H x\nR 1\nR 1\nD 1 urn:a\nE 2\n"
        self.assertEqual(combine(BytesIO(repeated), {"x"}, 1, True), read_bag(BytesIO(row), {"x"}))
        self.assertEqual(combine(BytesIO(row*2), {"x"}, 2, False), read_bag(BytesIO(repeated), {"x"}))
        for broken in (row.replace(b"a", b"b"), row[:-2], b"H x\nR 1\nE 1\n", b"H y\nE 0\n"):
            with self.assertRaises(ValueError):
                combine(BytesIO(row+broken), {"x"}, 2, False)

    def test_supported_shapes_are_exact(self):
        ring = SimpleNamespace(key="paths/645", query=b"SELECT * WHERE { ?x1 (<urn:p>)+ ?x1 }")
        self.assertEqual(expand(ring), ("HdtClosed", [b"SELECT * WHERE { ?x1 (<urn:p>/<urn:p>/(<urn:p>)+) ?x1 }"]))
        ring.query = ring.query.replace(b"+", b"*")
        with self.assertRaises(ValueError):
            expand(ring)
        arms = SimpleNamespace(key="c2rpqs/222", query=(
            b"SELECT * WHERE { ?x1 <p> ?x2 . ?x1 <q> ?x3 . ?x1 (<r>/(<s>)*) <a> . "
            b"?x1 (((<p>|(<p>/<p>))|((<p>/<p>)/<p>))|(((<p>/<p>)/<p>)/<p>)) <b> .  }"))
        interpreter, branches = expand(arms)
        self.assertEqual(interpreter, "HdtSupport")
        self.assertEqual([part.count(b"<p>") for part in branches], [2, 3, 4, 5])
        arms.query = arms.query.replace(b"<p>|", b"<q>|")
        with self.assertRaises(ValueError):
            expand(arms)

    def test_typed_literal_joins_preserve_both_witness_and_output_bags(self):
        import json
        from ordinal_arq import join, roots

        data = BytesIO(b"H x1\nR 77\nR 77\nR 41\nD 41 urn:b\nD 77 urn:a\nE 3\n")
        counts = roots(data)
        self.assertEqual(counts, {b"urn:a": 2, b"urn:b": 1})
        row = dict(x1=dict(type="uri", value="urn:a"), x2=dict(type="uri", value="urn:k"),
                   x3=dict(type="literal", value="z", **{"xml:lang": "de"}))
        answer = dict(head=dict(vars=["x1", "x2", "x3"]), results=dict(bindings=[row, row]))
        worker = SimpleNamespace(ask=lambda query: ({"jena_rows": 2}, json.dumps(answer).encode()))
        case = SimpleNamespace(variables={"x1", "x2", "x3"})
        self.assertEqual(join(worker, case, b"", counts, 4)["typed"][0], 4)
        self.assertEqual(join(worker, case, b"", counts, 3)["status"], "oversized_rows")
        with self.assertRaises(ValueError):
            roots(BytesIO(b"H x1\nR 1\nD 1 urn:>\nE 1\n"))
