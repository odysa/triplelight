"""Offline acceptance checks. No generator, store, JVM or engine bindings."""
import gzip
import json
from pathlib import Path
import unittest

from answers import XSD, bag, signature
import audit
from equality import cases, expected
import factorial
from prepare import check_queries
from relations import journals
from trial import blocks


ARTIFACT = Path(__file__).resolve().parents[2] / "results/system-sp2-v1"


def literal(text, kind=None):
    return {"type": "literal", "value": text, **({"datatype": XSD + kind} if kind else {})}


def blank(label):
    return {"type": "bnode", "value": label}


def body(names, rows):
    return json.dumps(dict(head=dict(vars=names), results=dict(bindings=rows))).encode()


class ResultTests(unittest.TestCase):
    def test_blank_bijection_preserves_incidence_across_bindings(self):
        def pairs(labels):
            return bag(["p", "v"], [dict(p=blank(label), v=literal(name))
                                    for label, name in zip(labels, ("a", "a", "b", "b"))])
        self.assertEqual(pairs("xyxy"), pairs("abba"))
        self.assertNotEqual(pairs("xyxy"), pairs("aabb"))
        self.assertNotEqual(pairs("xyxy"), pairs("aaaa"))
        with self.assertRaisesRegex(ValueError, "unverified_multi_blank"):
            bag(["p", "v"], [dict(p=blank("a"), v=blank("b"))])

    def test_datatypes_optional_slots_and_multiplicity(self):
        def mark(*rows):
            return bag(["v"], list(rows))
        one = dict(v=literal("1"))
        self.assertEqual(mark(one), mark(dict(v=literal("1", "string"))))
        self.assertNotEqual(mark(one), mark(dict(v=literal("1", "integer"))))
        self.assertNotEqual(mark(one), mark(one, one))
        self.assertNotEqual(mark({}), mark())
        self.assertNotEqual(mark({}), mark(dict(v=literal(""))))
        with self.assertRaisesRegex(ValueError, "undeclared_variable"):
            mark(dict(extra=literal("")))

    def test_year_groups_allow_only_tie_permutations(self):
        def record(year, name):
            return dict(yr=literal(str(year), "integer"), author=blank(name))
        a, b, c = record(9, "x"), record(9, "y"), record(10, "x")
        def result(*rows):
            return signature("q2", body(["yr", "author"], rows))
        self.assertEqual(result(a, b, c), result(b, a, c))
        self.assertTrue(result(a, b, c)["ordered"])
        self.assertFalse(result(a, c, b)["ordered"])
        self.assertEqual(result(a, b, c)["tie_excess"], 1)

    def test_page_both_boundaries_can_cut_identical_terms(self):
        rows = [dict(ee=literal(f"{(n + 1) // 2:02d}")) for n in range(62)]
        full = signature("q11full", body(["ee"], rows))
        self.assertEqual(full["boundary_ties"], [True, True])
        audit.check_page(signature("q11", body(["ee"], rows[50:60])), full)
        with self.assertRaisesRegex(ValueError, "page differs"):
            audit.check_page(signature("q11", body(["ee"], rows[48:58])), full)

    def test_strict_ask_and_no_duplicate_json_keys(self):
        self.assertEqual(signature("q12a", b'{"head":{},"boolean":false}'), {"boolean": False})
        with self.assertRaisesRegex(ValueError, "expected_ask"):
            signature("q12a", b'{"head":{},"boolean":0}')
        with self.assertRaisesRegex(ValueError, "duplicate_key"):
            signature("q12a", b'{"head":{},"boolean":true,"boolean":false}')

    def test_journal_projection_removes_cross_journal_duplicates(self):
        groups = {1: {"a", "b", "c"}, 2: {"b", "c"}, 3: {"a", "d"}}
        rows = [dict(name1=literal(x), name2=literal(y)) for x, y in ("ab", "ac", "ad", "bc")]
        self.assertEqual(journals(groups), bag(["name1", "name2"], rows))
        self.assertEqual(journals({}), bag(["name1", "name2"], []))

    def test_equality_table_counterexamples(self):
        records = {name: expected(name, case) for name, case in cases()}
        self.assertEqual(sum(map(len, records.values())), 37)
        self.assertEqual(records["duplicates"]["pairs"]["rows"], 24)
        self.assertEqual(records["numeric"]["pairs"]["rows"], 12)
        self.assertEqual(records["duplicates"]["distinct"]["rows"], 2)
        self.assertEqual(records["mixed"]["pairs"]["rows"], 3)
        self.assertFalse(records["nan"]["ask"]["boolean"])
        self.assertTrue(records["dates"]["ask"]["boolean"])
        self.assertEqual(records["opaque"]["coalesce"]["rows"], 1)


class LedgerTests(unittest.TestCase):
    def data(self):
        return json.loads(gzip.decompress((ARTIFACT / "observations.json.gz").read_bytes()))["10000"]

    def test_balanced_panels(self):
        self.assertEqual(sum(len(m) * len(q) for _, _, m, q in blocks()), 408)
        self.assertEqual(sum(len(m) * len(q) for _, _, m, q in blocks(True)), 24)

    def test_published_tables(self):
        factorial.replay(ARTIFACT)

    def test_changed_frame_and_false_equality_match_are_rejected(self):
        data = self.data()
        hashes = data["trial"][0]["graph"]["upstream"]["queries"]
        hashes["q1"]["request"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "changed upstream"):
            check_queries(hashes)
        rows = json.loads(gzip.decompress((ARTIFACT / "observations.json.gz").read_bytes()))["equality"]
        next(x for x in rows["main"] if x.get("matches") is False)["matches"] = True
        with self.assertRaisesRegex(ValueError, "altered verification"):
            audit.audit_equality(rows, data)

    def test_factorial_separates_shared_savings_from_interactions(self):
        cells = {"off": 20, "A": 19, "S": 20, "T": 17, "AS": 16, "AT": 16, "ST": 17, "AST": 14}
        effects = factorial.effects({key: {"total": value} for key, value in cells.items()})
        self.assertEqual({k: x["total"] for k, x in effects.items()},
                         {"A": 1, "S": 0, "T": 3, "AS": 3, "AT": 0, "ST": 0, "AST": -1})
        with self.assertRaisesRegex(ValueError, "incomplete factorial"):
            factorial.effects({"off": {}})

    def test_answers_with_only_direct_coverage_stay_visible(self):
        data = json.loads(gzip.decompress((ARTIFACT / "observations.json.gz").read_bytes()))["1000000"]
        answers, detail = audit.references(data)
        self.assertEqual(answers["q4"]["rows"], 2_583_025)
        self.assertEqual(detail["witnesses"]["q4"], ["relations"])
        self.assertEqual(detail["witnesses"]["q5a"], ["relations"])

    def test_missing_failure_and_displaced_trial_are_rejected(self):
        data = self.data()
        answers, _ = audit.references(data)
        data["trial"].remove(next(r for r in data["trial"] if r.get("status") == "unexpected_result"))
        with self.assertRaisesRegex(ValueError, "displaced"):
            audit.audit_panel(data, False, answers)

    def test_mismatch_cannot_be_admitted_as_verified_or_silently_removed(self):
        data = self.data()
        answers, _ = audit.references(data)
        row = next(r for r in data["trial"] if r.get("query") == "q2")
        row["answer"]["ordered"] = False
        rows, _, _ = audit.audit_panel(data, False, answers)
        self.assertEqual(len(rows), 408)
        self.assertEqual(sum(r["verdict"] == "wrong_order" for r in rows), 1)

    def test_altered_query_controls_fail_closed(self):
        data = self.data()
        answers, _ = audit.references(data)
        data["trial"][1]["policy"]["query"].clear()
        with self.assertRaisesRegex(ValueError, "contract"):
            audit.audit_panel(data, False, answers)

    def test_disagreement_between_external_references_requires_investigation(self):
        data = self.data()
        row = next(r for r in data["ref"] if r.get("query") == "q12a")
        row["answer"]["boolean"] = False
        with self.assertRaisesRegex(ValueError, "reference disagreement"):
            audit.references(data)


if __name__ == "__main__":
    unittest.main()
