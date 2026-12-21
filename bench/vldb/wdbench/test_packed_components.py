"""Synthetic tests for exact component arithmetic and result caps."""

import json
from types import SimpleNamespace
import unittest

from packed_components import classify, components, count, count_query
from packed_dispatch import triples
from prepare import Case


class Components(unittest.TestCase):
    def test_transitive_predicate_variables_and_ground_atoms(self):
        case = Case("multiple_bgps", 1,
                    b'SELECT * WHERE { ?x1 <p> <a> . <a> ?x2 <b> . ?x2 <q> ?x1 . <c> <r> " . " }')
        atoms = triples(case)
        self.assertEqual(components(atoms), [atoms[:3], atoms[3:]])
        self.assertEqual(count_query(atoms[3:]), b'SELECT (COUNT(*) AS ?n) WHERE { <c> <r> " . " }')

    def test_duplicate_atoms_and_distinct_variables_stay_separate(self):
        a = (b"?x1", b"<p>", b"<a>")
        b = (b"?x2", b"<p>", b"<a>")
        self.assertEqual(components([a, b, a]), [[b], [a, a]])

    def test_unknown_factor_might_still_be_zero(self):
        self.assertEqual(classify([100_001, None], 100_000), ("unknown", None))
        self.assertEqual(classify([0, None], 100_000), ("zero", 0))
        self.assertEqual(classify([1000, 100], 100_000), ("under_cap", 100_000))
        self.assertEqual(classify([2**60, 2**60], 100_000), ("over_cap", 2**120))

    def test_only_fully_typed_counts_are_accepted(self):
        def ask(value):
            cell = {"type": "literal", "datatype": "http://www.w3.org/2001/XMLSchema#integer", "value": value}
            data = {"head": {"vars": ["n"]}, "results": {"bindings": [{"n": cell}]}}
            reply = ({"status": "ok", "id_rows": 1}, json.dumps(data).encode())
            return count(SimpleNamespace(ask=lambda q: reply), b"unused")
        self.assertEqual(ask("42"), {"status": "ok", "count": 42})
        for invalid in ("-1", "1.5", "1e8"):
            self.assertEqual(ask(invalid), {"status": "invalid_answer"})
        stalled = SimpleNamespace(ask=lambda q: ({"status": "timeout"}, None))
        self.assertEqual(count(stalled, b"unused"), {"status": "timeout"})
