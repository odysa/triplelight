"""Regression controls for anonymous observations, role eligibility and fixed physical slots."""
import unittest
from itertools import combinations
from types import SimpleNamespace

from . import collision, finite, placement, relative
from .. import grammar


class Scope(unittest.TestCase):
    @staticmethod
    def shape(body):
        clause, = grammar.branches(body.encode())
        return relative.chain(SimpleNamespace(mode="ANCHORED", pattern=clause))

    def test_roles(self):
        self.assertEqual(self.shape("?x1 <urn:p> <urn:a> . ?x1 <urn:q> ?x2"), "dD")
        self.assertEqual(self.shape("?x1 <urn:p>* <urn:a> . ?x2 <urn:q> ?x1 . ?x2 <urn:t> ?x3"), "sdD")
        self.assertEqual(self.shape("<urn:a> <urn:p> ?x1 . ?x2 <urn:p>* ?x1 . ?x3 <urn:u> ?x2"), "Dsd")

    def test_reject(self):
        for body in ["?x1 <urn:p> <urn:a> . ?x1 <urn:q> <urn:b>",
                     "?x1 <urn:p> <urn:a> . ?x1 <urn:q> ?x1",
                     "?x1 <urn:p> <urn:a> . ?x1 <urn:q> ?x2 . ?x1 <urn:t> ?x3",
                     "?x1 (<urn:p>|<urn:q>)+ <urn:a>", "?x1 ?x2 <urn:a>"]:
            self.assertIsNone(self.shape(body))

    def test_arithmetic(self):
        verified = finite.verify()
        self.assertEqual(verified["direct"], 1200)
        self.assertEqual(verified["inner"]["checked"], 13824)
        self.assertEqual(verified["terminal"]["checked"], 24960)

    def test_star_without_predicate(self):
        old = relative.View(0, "sdD", "", 0, 1, dict(discoveries=1))
        star = relative.View(0, "sdD", "p", 0, 3, dict(traversals=2))
        self.assertIsNone(relative.terminal_closure(star, 3, [old]))

    def test_incomplete_child(self):
        metrics = dict(traversals=1, lookups=5, discoveries=1)
        target = relative.View(1, "Dsd", "D", 0, 1, metrics)
        self.assertIsNone(relative.inner_closure(target, 1, [target]))

    def test_wrong_weight(self):
        metrics = dict(traversals=2, lookups=6, discoveries=2, visits=6)
        target = relative.View(1, "Dsd", "D", 0, 5, metrics)
        with self.assertRaises(ValueError):
            relative.inner_closure(target, 2, [target])


class Placement(unittest.TestCase):
    def test_two_physical_layouts(self):
        a, b = collision.CODES
        self.assertEqual([collision.slot(k) for k in a], [1789758, 1389052, 1789758])
        self.assertEqual([collision.slot(k) for k in b], [1789758, 1389052, 1389052])
        for n in (1, 8):
            left, right = [collision.graph(i, n) for i in (0, 1)]
            self.assertNotEqual(left, right)
            self.assertEqual(len(set(left.splitlines())), len(set(right.splitlines())))

    def test_trace_counts(self):
        evidence = placement.validate()
        self.assertEqual(evidence["graphs"], 1099)
        self.assertEqual(evidence["known_only"], 67)
        self.assertEqual(evidence["both_witnesses"], 1032)

    def test_certificate(self):
        edges = list(combinations(range(3), 2))
        trace = placement.build(3, edges, (0, 1, 2))
        original, change = [placement.observations(trace.blocks, assignment)
                            for assignment in (trace.known, trace.changed)]
        self.assertEqual(original[0], change[0])
        self.assertEqual((original[1], change[1]), (2, 0))
        with self.assertRaises(ValueError):
            placement.build(3, edges, (0, 0, 1))
        # Violating a single vertex-color edge also corrupts the aggregate flush.
        bad = list(trace.known)
        bad[-6] = bad[-8]
        self.assertNotEqual(placement.observations(trace.blocks, bad)[0], original[0])
