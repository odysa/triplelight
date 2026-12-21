import unittest

from factor_fixtures import fixtures, graph
from factor_scope import digest, labels, mirror, parse


def body(text):
    return f"SELECT * WHERE {{ {text} }}".encode()


def classify(text):
    return labels(*parse(body(text)))


class Scope(unittest.TestCase):
    def test_anchored_and_independent_candidates(self):
        anchor = "?x1 <urn:a> <urn:b>"
        arm = "OPTIONAL { ?x1 <urn:c> ?x2 }"
        other = "?x3 <urn:d> ?x4"
        self.assertIn("anchored-unary", classify(f"{anchor} {arm}"))
        self.assertIn("optional-product", classify(f"{anchor} . {other} {arm}"))
        self.assertIn("joined-product", classify(f"{anchor} . {other} . ?x3 <urn:e> ?x5"))
        self.assertEqual(classify(f"{anchor} . {other}"), ["singleton-product"])
        arms = [arm.replace("?x2", f"?x{i}") for i in range(2, 18)]
        self.assertIn("eligible", classify(anchor + " " + " ".join(arms[:-1])))
        self.assertNotIn("eligible", classify(anchor + " " + " ".join(arms)))

    def test_unsafe_groups(self):
        anchor = "?x1 <urn:a> <urn:b>"
        for failed in [
            "?x1 <urn:p> ?x1",
            "?x1 ?x2 ?x3",
            "?x1 <urn:p> ?x2 . ?x1 <urn:q> ?x2",
            "?x1 <urn:p> ?x2 OPTIONAL { ?x1 <urn:p> ?x3 }",
            "?x1 <urn:p> ?x2 } OPTIONAL { ?x2 <urn:q> ?x3",
            "?x4 <urn:p> ?x3",
        ]:
            self.assertNotIn("eligible", classify(f"{anchor} OPTIONAL {{ {failed} }}"))
        cross = "?x1 <urn:p> ?x2 . ?x4 <urn:p> ?x5"
        self.assertIn("cross-group", classify(f"{anchor} . ?x4 <urn:p> ?x3 OPTIONAL {{ {cross} }}"))

    def test_mirror_changes_projection_only(self):
        q = body(r'?x1 <urn:p> "SELECT * WHERE"@en OPTIONAL { ?x1 <urn:p> ?x2 }')
        self.assertTrue(mirror(q).endswith(q.removeprefix(b"SELECT * WHERE")))
        self.assertIn("eligible", labels(*parse(q)))
        for invalid in [q[:-2], body("?x1 <urn:p> ?x2 FILTER(true)"), body("OPTIONAL { ?x1 <urn:p> ?x2")]:
            with self.assertRaises(ValueError):
                parse(invalid)

    def test_construction(self):
        facts = list(graph())
        self.assertEqual(len(facts), 10336)
        self.assertEqual(len(set(facts)), len(facts))
        self.assertEqual(digest(b"".join(facts)), "cd6d86388b611423a7bf28a5cf03b292cef87d470472fe1cc3a10bd4c986f7f8")
        self.assertEqual(len({f.query() for f in fixtures()}), 12)
        for f in fixtures():
            self.assertIn("eligible", classify(f.body))
