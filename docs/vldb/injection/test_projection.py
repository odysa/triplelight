"""Check projection and multiplicity boundaries without opening any WDBench graph."""
from dataclasses import replace
from itertools import product
from math import isqrt, prod
import unittest

from . import grammar, projection_report, projection_tiny, upper
from ..cardinality import java
from audit_pack import parse as parse_packet
from .mutations import A, B, C, D, P, Q, X, Y, Z
from .tiny import Pattern


def parse(*atoms):
    return grammar.read(Pattern(atoms).case(1))


def exhaustive(width, choices, degree):
    possible = []
    for copies in product(range(degree + 1), repeat=len(choices)):
        sizes = zip(choices, copies, strict=True)
        cover = [(s, count, choices[s][0]) for s, count in sizes]
        n = prod(amount ** count for _, count, amount in cover)
        if not n or all(sum(count for s, count, _ in cover if s >> j & 1) >= degree for j in range(width)):
            possible.append(n)
    if not possible:
        return None
    cost = min(possible)
    return cost if degree == 1 else isqrt(cost)


class Projections(unittest.TestCase):
    def test_cover_optimum(self):
        for widths in product((None, 0, 1, 3), repeat=4):
            groups = {i: (n, None) for i, n in enumerate(widths) if n is not None}
            for degree in (1, 2):
                bound = upper.minimize(2, groups, degree)
                self.assertEqual(None if bound is None else bound.size, exhaustive(2, groups, degree))
        for values in product((None, 2, 5), repeat=4):
            groups = {k: (n, None) for k, n in zip((1, 3, 5, 6), values, strict=True) if n is not None}
            for degree in (1, 2):
                bound = upper.minimize(3, groups, degree)
                self.assertEqual(None if bound is None else bound.size, exhaustive(3, groups, degree))

    def test_triangle(self):
        # The complete directed graph with all loops has n² edges and n³ triangles.
        source = {"edge": parse((X, P, Y))}
        target = parse((X, P, Y), (Y, P, Z), (Z, P, X))
        for n in (1, 3, 2**90 + 1):
            sizes = {"edge": n * n}
            (plain, half), proof = upper.Index(source, sizes).solve("target", target)
            self.assertEqual((plain, half), (n**4, n**3))
            if n > 1:
                self.assertEqual(len(proof[0][1].witnesses), 3)

    def test_path_proof_internal_vertex_cannot_pay_for_a_column(self):
        # S has just an endpoint pair. T may have arbitrarily many distinct
        # middle vertices between them, even if projected away.
        source = {"path": parse((A, ("+", P), B))}
        sizes = {"path": 1}
        target = parse((A, ("/", P, P), B))
        graph = [(A, P, C), (C, P, B), (A, P, D), (D, P, B)]
        self.assertEqual(len(Pattern(((A, ("+", P), B),)).bag(graph)), 1)
        self.assertEqual(len(Pattern(((A, ("/", P, P), B),)).bag(graph)), 2)
        index = upper.Index(source, sizes)
        self.assertIsNone(index.solve("target", target))
        options = index.offers("target", target[0])
        self.assertTrue(options)
        for _, proof in options.values():
            with self.assertRaises(ValueError):
                upper.verify(target[0], "target", source, sizes, upper.Bound(1, 1, (proof,)))

    def test_free_endpoints_can_also_cover_the_middle(self):
        # The earlier attempted counterexample omitted the endpoint anchors.
        # Then a one-edge path can certify each adjoining pair separately.
        source = {"path": parse((X, ("+", P), Y))}
        target = parse((X, ("/", P, P), Y))
        (plain, _), _ = upper.Index(source, {"path": 5}).solve("target", target)
        self.assertEqual(plain, 25)

    def test_duplicate_branches_and_false_coverage(self):
        target = parse((X, ("|", P, P), Y))
        source = {"p": parse((X, P, Y))}
        sizes = {"p": 4}
        result, pairs = upper.Index(source, sizes).solve("target", target)
        self.assertEqual(result, (8, 8))
        proof = pairs[0][0]
        with self.assertRaises(ValueError):
            upper.verify(target[0], "p", source, sizes, proof)
        with self.assertRaises(ValueError):
            upper.verify(target[0], "target", source, sizes, replace(proof, degree=2))
        with self.assertRaises(ValueError):
            upper.verify(target[0], "target", source, sizes, replace(proof, size=5))

    def test_optional_slots_do_not_enter_the_upper_projection(self):
        child = Pattern(((X, Q, Z),))
        opt = grammar.read(Pattern(((X, P, Y),), (child,)).case(1))
        target = parse((X, P, Y), (X, Q, Z))
        index = upper.Index({"opt": opt}, {"opt": 7})
        self.assertIsNone(index.solve("target", target))
        self.assertEqual(index.solve("single", parse((X, P, Y)))[0], (7, 7))
        self.assertIsNone(index.solve("outer", opt))
        empty = upper.Index({"opt": opt}, {"opt": 0})
        self.assertEqual(empty.solve("target", target)[0], (0, 0))

    def test_receipt_pin(self):
        folder = java.EVIDENCE.parent / "wd-path-projections"
        data = parse_packet((folder / "frozen.json").read_bytes())
        self.assertFalse(projection_report.blocked(data))
        self.assertEqual(data["assigned"], 481)
        self.assertEqual([data["stages"][k]["new"] for k in ("historical", "calibrated", "diagnostic")],
                         [2, 22, 22])
        data["assigned"] += 1
        self.assertTrue(projection_report.blocked(data))

    def test_selected_tiny_masks(self):
        report = projection_tiny.sweep(3)
        self.assertEqual(report["contradictions"], [])
        self.assertGreater(report["totals"]["covered"], 0)
        self.assertGreater(report["totals"]["uncovered"], 0)
