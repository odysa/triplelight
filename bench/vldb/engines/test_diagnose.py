"""Restrict the tied-order explanation to the observed query and complete answers."""
from copy import deepcopy
import unittest

from diagnose import digest, explain

QUERY = "SELECT ?v ?k WHERE { ?v <urn:p> ?k } ORDER BY DESC(?k) LIMIT 20"


def result(pairs):
    rows = [{name: {"type": "literal", "value": value} for name, value in zip(("k", "v"), row)}
            for row in pairs]
    return {"head": {"vars": ["k", "v"]}, "results": {"bindings": rows}}


class Diagnostics(unittest.TestCase):
    def setUp(self):
        self.reference = result([("B", "1"), ("B", "2"), ("A", "3")])
        self.reverse = result([("B", "2"), ("B", "1"), ("A", "3")])

    def compare(self, peer, query=QUERY):
        return explain(peer, digest(self.reference, True), digest(peer, True), query,
                       "virtuoso", self.reference)

    def test_equal_keys_can_trade_places(self):
        self.assertEqual(self.compare(self.reverse), (0, True))

    def test_keys_multiplicity_and_secondary_order_are_strict(self):
        for pairs in [[("A", "3"), ("B", "1"), ("B", "2")],
                      [("B", "2"), ("B", "2"), ("A", "3")]]:
            with self.assertRaises(ValueError):
                self.compare(result(pairs))
        with self.assertRaises(ValueError):
            self.compare(self.reverse, QUERY.replace("LIMIT", "?v LIMIT"))

    def test_both_timed_digests_must_match_first(self):
        ref, peer = digest(self.reference, True), digest(self.reverse, True)
        for a, b in [(peer, peer), (ref, ref)]:
            with self.assertRaises(ValueError):
                explain(deepcopy(self.reverse), a, b, QUERY, "virtuoso", self.reference)
