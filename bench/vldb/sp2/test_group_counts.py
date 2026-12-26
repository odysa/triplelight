"""The grouped oracle must not hide duplicate rows or change the RDF terms."""
from copy import deepcopy
import json
import unittest

import group_counts as g


def line(subject, predicate, obj):
    return b" ".join((subject, predicate, obj, b".\n"))


def literal(value, kind=None):
    term = {"type": "literal", "value": str(value)}
    if kind:
        term["datatype"] = g.XSD + kind
    return term


class Groups(unittest.TestCase):
    def test_hidden_witnesses(self):
        # Two authors share a label. Repeating a triple does not add a witness.
        lines = []
        for a in (b"_:a", b"_:aa", b"_:b", b"_:c"):
            lines.append(line(a, g.NAME, b'"' + a[2:3] + b'"'))
        for i, journal, authors in [(1, 1, "a aa b"), (2, 1, "c"), (3, 2, "b a")]:
            doc = f"<urn:d{i}>".encode()
            lines.append(line(doc, g.TYPE, g.ARTICLE))
            lines.append(line(doc, g.JOURNAL, f"<urn:j{journal}>".encode()))
            for author in authors.split():
                lines.append(line(doc, g.CREATOR, b"_:" + author.encode()))
        bags = g.incidence(lines + lines[::-1])
        self.assertEqual(g.enumerate_groups(bags, "name1"), {"a": (5, 2, 2), "b": (1, 1, 1)})
        self.assertEqual(g.enumerate_groups(bags, "name2"), {"b": (3, 1, 2), "c": (3, 2, 1)})
        reports = dict(g.grade(bags, []))
        self.assertEqual(len(reports), 8)
        self.assertTrue(all(row["rows"] == 2 for row in reports.values()))
        self.assertEqual(g.enumerate_groups({1: {"a": 3}}, "name1"), {})

    def test_typed_result(self):
        schema = ["name1", "partners"]
        rows = {"a": (2,), "b": (1,)}
        bindings = [{"name1": literal("b"), "partners": literal(1, "integer")},
                    {"name1": literal("a", "string"), "partners": literal(2, "integer")}]

        def verify(answers):
            g.verify({"head": {"vars": schema}, "results": {"bindings": answers}}, schema, rows)

        verify(bindings)
        for bad in (bindings[:1], bindings * 2, [bindings[0], bindings[0]]):
            with self.assertRaises(ValueError):
                verify(bad)
        for field, value in (("partners", literal(2, "integer")), ("partners", literal("01", "integer")),
                             ("partners", literal(1, "decimal")), ("partners", literal(1)),
                             ("name1", dict(literal("b"), **{"xml:lang": "en"}))):
            broken = deepcopy(bindings)
            broken[0][field] = value
            with self.assertRaises(ValueError):
                verify(broken)
        with self.assertRaises(ValueError):
            json.loads('{"bindings": [], "bindings": []}', object_pairs_hook=g.unique)
