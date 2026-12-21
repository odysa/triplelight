import json
import unittest

from paired_scope import cases_by_shape, direct, evidence
from prepare import Case


def case(text, kind="multiple_bgps", number=1):
    return Case(kind, number, f"SELECT * WHERE {{ {text} }}".encode())


class WrittenAlternatives(unittest.TestCase):
    def test_positive_control_and_nonbinding_companion(self):
        anchor = "?x1 <urn:p> <urn:o> . "
        osp = "<urn:s> ?x2 <urn:t> . "
        extension = "?x1 ?x2 ?x3"
        labels = cases_by_shape(direct(case(anchor + osp + extension))[0])
        self.assertTrue(labels["pos_osp"] and labels["pos_osp_extension"])
        labels = cases_by_shape(direct(case(anchor + osp + "?x1 ?x4 ?x3"))[0])
        self.assertTrue(labels["pos_osp"])
        self.assertFalse(labels["pos_osp_extension"])
        labels = cases_by_shape(direct(case(anchor + "?x1 ?x2 <urn:t>"))[0])
        self.assertTrue(labels["pos_object_only"] and labels["pos_object_same_subject"])
        self.assertFalse(labels["pos_osp"])

    def test_optional_visibility_and_multiplicity(self):
        atom = "?x1 <urn:a> <urn:b>"
        arms = "OPTIONAL { ?x1 <urn:a> <urn:c> OPTIONAL { ?x2 <urn:z> <urn:c> } }"
        left, whole, paths = direct(case(f"{atom} . {atom} {arms}", "opts"))
        self.assertEqual((len(left), len(whole), paths), (2, 4, 0))
        self.assertTrue(cases_by_shape(left)["repeated_pos"])
        self.assertFalse(cases_by_shape(left)["distinct_pos"])
        self.assertTrue(cases_by_shape(whole)["shared_object_distinct_predicates"])
        self.assertTrue(cases_by_shape(whole)["shared_subject_distinct_objects"])

    def test_paths_are_opaque_and_dots_in_iris_are_safe(self):
        text = "?x1 <urn:a.v> <urn:b> . ?x2 ^<urn:c> <urn:d> . ?x3 (<urn:p>|<urn:t>)* ?x4 ."
        left, whole, paths = direct(case(text, "c2rpqs"))
        self.assertEqual((left, paths), ([(b"?x1", b"<urn:a.v>", b"<urn:b>")], 2))
        self.assertEqual(whole, left)
        for invalid in ["?x1 FILTER ?x2", "?x1 ^?x2 ?x3", "?x1 <urn:p>+ ?x2 . .", "?x1 <urn:p>"]:
            with self.assertRaises(ValueError):
                direct(case(invalid, "paths"))

    def test_evidence_preserves_unknowns_and_failures(self):
        a, b = [case("?x1 <urn:private> <urn:b>", number=i) for i in (1, 2)]
        outcomes = ({a.key: [3, "x"], b.key: "memory_limit"}, {a.key: [3, "y"], b.key: "timeout"},
                    {a.key: 3, b.key: None}, {a.key: [3, "x"], b.key: "oversized_bytes"})
        first, second = evidence([a, b], outcomes), evidence([b, a], outcomes)
        self.assertEqual(first, second)
        self.assertNotIn("urn:private", json.dumps(first))
        self.assertNotIn(a.key, json.dumps(first))
        self.assertEqual(first["known_counts"], 1)
        self.assertEqual(first["ids_jena"], {"typed_pairs": 1, "mismatches": 1})
        self.assertEqual(first["ids_http"], {"typed_pairs": 1, "mismatches": 0})
        self.assertEqual(first["ids"], {"ok": 1, "memory_limit": 1})
        self.assertNotEqual(first["cohort"], evidence([a], outcomes)["cohort"])
