import unittest

from . import account, anchors, binding, conservation, prefix, refine
from .. import grammar


def simple(term):
    atom = grammar.edge(b"<urn:a>", b"<urn:p>", b"?x1")
    return binding.Seed("ANCHORED", True, grammar.Clause((atom,)), term)


def pair():
    direct = simple((0,))
    tail = grammar.branches(b"<urn:b> <urn:p>* ?x2 . ?x2 <urn:q> ?x3")[0]
    complex_seed = binding.Seed("ANCHORED", False, tail, (1,))
    return (direct, complex_seed), (anchors.Head(0, 1, "DIRECT"), anchors.Head(1, 2, "STAR"))


class Hydration(unittest.TestCase):
    def test_disclosure(self):
        forms = {"xy": {(0, 1): 1}, "y": {(1,): 1}, "xz": {(0, 2): 1}, "control": {(1,): 1}}
        record = dict(roster=["xz", "control"], controls=["control"])
        plans = {"xz": (simple((0,)), simple((2,))), "control": (simple((1,)),)}
        learner = prefix.Prefix(forms, {"xy": 35, "y": 7}, record, plans)
        self.assertEqual(learner.propose("xz"), ("probe", None, (5, None)))
        learner.accept("xz", 55)
        self.assertEqual(learner.propose("xz"), ("known", 55, (5, 11)))
        self.assertEqual(learner.propose("control"), ("control", None, ()))

    def test_seed_binding(self):
        seeds, heads = pair()
        atoms = seeds[0].pattern.required + seeds[1].pattern.required
        anchors.match(heads, atoms, seeds)
        with self.assertRaisesRegex(ValueError, "moved"):
            anchors.match(heads[::-1], atoms, seeds)

    def test_slot_aliases_and_route_kind(self):
        clause = grammar.branches(b"?x1 <urn:p> ?x2 . ?x2 <urn:q>* ?x1")[0]
        good = [b"A ?1 ?2 DIRECT NONE +<urn:p>", b"A ?2 ?1 STAR NONE +<urn:q>"]
        self.assertTrue(binding.same_terms(clause, good))
        for line in (b"A ?2 ?2 STAR NONE +<urn:q>", b"A ?2 ?1 PLUS NONE +<urn:q>",
                     b"A ?2 ?1 STAR NONE -<urn:q>"):
            self.assertFalse(binding.same_terms(clause, [good[0], line]))

    def test_flat_selection(self):
        clause, = grammar.branches(b"<urn:a> <urn:p>* ?x1 . ?x1 <urn:p> ?x2 . <urn:b> <urn:q> <urn:c>")
        seeds = list(binding.components(clause, {}))
        self.assertEqual([s.tag() for s in seeds], ["CONSTANT+", "ANCHORED-"])
        with self.assertRaisesRegex(ValueError, "untrusted"):
            account.lower(seeds[1], 8)

    def test_first_possible_write(self):
        _, heads = pair()
        seen = set()
        self.assertEqual(anchors.first([heads[1]], seen), (True,))
        self.assertEqual(anchors.first(heads + heads, seen), (True, False, False, False))

    def test_mass(self):
        self.assertEqual(refine.rounded_total(120, 3), 15)
        self.assertEqual(refine.rounded_total(2**60, 4), 2**17)
        self.assertEqual(refine.rounded_total(2**60 + 1, 4), 2**17 + 1)
        self.assertEqual(refine.misses([(8, False), (11, False), (9, True)], 1), 17)

    def test_inferred_miss(self):
        seeds, heads = pair()
        metrics = dict(lookups=4, hits=1, writes=3, searches=4, visits=1007,
                       traversals=1, discoveries=2, peak_live=2)
        row = dict(status="count", rows=5000, metrics=metrics)
        inputs = (row, seeds, (1000, None), heads, (False, True))
        self.assertEqual(refine.refine(*inputs)["lower"], 0)
        outcome = conservation.invert(*inputs)
        self.assertEqual((outcome["lower"], outcome["upper"]), (1001, 1001))
        metrics["visits"] = 900
        with self.assertRaisesRegex(ValueError, "no feasible"):
            conservation.invert(*inputs)

    def test_positive_nested_component_requires_lookup(self):
        seeds, heads = pair()
        metrics = dict(lookups=2, hits=1, writes=1, searches=1, visits=13,
                       traversals=0, discoveries=0, peak_live=0)
        row = dict(status="count", rows=65, metrics=metrics)
        found = conservation.invert(row, seeds, (13, None), heads, (False, False))
        self.assertEqual((found["lower"], found["upper"]), (14, 14))
        metrics.update(hits=0, writes=2)
        with self.assertRaisesRegex(ValueError, "no feasible"):
            conservation.invert(row, seeds, (13, None), heads, (False, False))

    def test_partial_divisibility(self):
        seeds, _ = pair()
        with self.assertRaisesRegex(ValueError, "incompatible"):
            account.claim(seeds, (13, None), dict(rows=64))
