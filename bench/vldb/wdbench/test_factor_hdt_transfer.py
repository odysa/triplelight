"""Synthetic shape controls for the independent bag and projection audit."""

from dataclasses import replace
from pathlib import Path
import unittest

from factor_hdt_capture import Selection
from factor_hdt_transfer import Case, VARIANTS, controls, explicit, generated
from factor_scope import digest, parse


def template():
    query = (b"SELECT * WHERE { ?x1 <urn:required> <urn:C> "
             b"OPTIONAL { ?x1 <urn:p> ?x2 . ?x1 <urn:q> ?x3 } }")
    return Selection(query, ("x1", "x2", "x3"), "typed")


class Generated(unittest.TestCase):
    def test_syntactic_alias_and_disjoint_predicates(self):
        query = b"SELECT * WHERE { ?x1 <urn:p> ?x2 OPTIONAL { ?x1 <urn:p> ?x3 } }"
        original = replace(template(), query=query)
        generated_cases = [generated(original, rank, tag) for rank in (1, 12) for tag in VARIANTS]
        seen = set()
        for case in generated_cases:
            self.assertNotIn(b"<urn:p>", case.query)
            left, arms = parse(case.query)
            self.assertEqual(left[0][1], arms[0][0][0][1])
            self.assertNotIn(left[0][1], seen)
            seen.add(left[0][1])
        # A required atom can satisfy an OPTIONAL with the same predicate.
        case = generated(original, 12, "mandatory")
        self.assertEqual(controls(case)[2]["rows_with_unbound"], 0)
        self.assertEqual(controls(case)[0]["typed"][0], 2)

    def test_partial_extension_disappears_as_a_unit(self):
        case = generated(template(), 0, "partial")
        bindings = explicit(case)["results"]["bindings"]
        self.assertEqual(sorted(sorted(row) for row in bindings), [["x1"], ["x1", "x2", "x3"]])
        complete, (projected, answer), counts = controls(case)
        self.assertEqual(projected.columns, ("x1",))
        self.assertEqual(counts["rows_with_unbound"], 1)
        self.assertEqual(answer["typed"][0], 2)
        self.assertEqual(complete["typed"][0], 2)
        self.assertNotEqual(complete, answer)

    def test_independent_witnesses_keep_duplicate_projections(self):
        case = generated(template(), 0, "repeated")
        complete, (_, projected), counts = controls(case)
        self.assertEqual(complete["typed"][0], 5)
        self.assertEqual(projected["typed"][0], 5)
        self.assertEqual(counts["rows_with_unbound"], 1)
        self.assertEqual(counts["duplicated_projects"], 1)
        self.assertEqual(counts["excess_projected_rows"], 3)

    def test_self_join_and_disconnected_cartesian_product(self):
        query = (b"SELECT * WHERE { ?x1 <urn:p> ?x1 . ?x2 <urn:q> <urn:A> "
                 b"OPTIONAL { ?x1 <urn:s> ?x3 } }")
        facts = frozenset({(b"<urn:a>", b"<urn:p>", b"<urn:b>"),
                           (b"<urn:a>", b"<urn:p>", b"<urn:a>"),
                           (b"<urn:b>", b"<urn:q>", b"<urn:A>"),
                           (b"<urn:c>", b"<urn:q>", b"<urn:A>"),
                           (b"<urn:a>", b"<urn:s>", b"<urn:b>"),
                           (b"<urn:a>", b"<urn:s>", b"<urn:a>")})
        case = Case(query, "control", ("x1", "x2", "x3"), facts)
        complete, (_, projected), counts = controls(case)
        self.assertEqual(complete["typed"][0], 4)
        self.assertEqual(projected["typed"][0], 4)
        self.assertEqual(counts["excess_projected_rows"], 2)

    def test_declines_outside_grammar(self):
        for lhs in (b'?x1 <urn:p> "lexical"', b"?x1 ?x2 <urn:C>"):
            text = b"SELECT * WHERE { " + lhs + b" OPTIONAL { ?x1 <urn:q> ?x3 } }"
            with self.assertRaises(ValueError):
                generated(replace(template(), query=text), 0, "partial")

    def test_receipt(self):
        report = Path(__file__).resolve().parents[2] / "results/optional-hdt/transfer.json"
        self.assertEqual(digest(report.read_bytes()),
                         "6936a0acdab30db9ac019d5f860e863830d2f56831e3ae673d9f474e1c370f1c")
