"""Verify exact signs, zero cases, roots and graph-boundary reductions."""
from collections import Counter
from fractions import Fraction
from itertools import product
from math import prod
import unittest

from . import factor_counts, factor_forms, factor_products, factor_span, grammar, tiny
from .projection_comparison import EVIDENCE
from audit_pack import parse
from .mutations import A, B, P, Q, X, Y, Z, L


def solve(known, *extra, sums=True):
    names = list(known) + list(extra)
    equations = {k: Counter(tuple(sorted(s)) for s in k.split("+")) for k in names}
    return factor_counts.Equations(equations, known).infer(sums=sums)[0]


def form(*atoms):
    return factor_forms.polynomial(grammar.read(tiny.Pattern(atoms).case(1)))


class FactorEquations(unittest.TestCase):
    def test_ratios(self):
        known = {"ab": 6, "bc": 9, "ax+cx": 25}
        values = solve(known, "ax", "cx", "x")
        self.assertEqual(values, known | {"ax": 10, "cx": 15})
        self.assertEqual(solve(known, "ax", "cx", "x", sums=False), {"ab": 6, "bc": 9})
        self.assertEqual(solve({"ab": 6, "bd": 15, "cd": 35}, "ac")["ac"], 14)
        self.assertEqual(solve({"ab": 6, "ac": 15, "bc": 10}, "a", "b", "c")["b"], 2)
        self.assertEqual(solve({"a+b": 4, "b+c": 7, "a+c": 9}, "abc")["abc"], 18)
        self.assertEqual(solve({"a+a": 200_000}, "a")["a"], 100_000)

    def test_zero_and_support(self):
        self.assertEqual(solve({"ab": 0}, "a", "b", "aab"), {"ab": 0, "aab": 0})
        self.assertEqual(solve({"ab": 0, "ac+ad": 5}, "b")["b"], 0)
        self.assertEqual(solve({"ab": 6, "bc": 9, "ax+cx": 0}, "x")["x"], 0)
        self.assertEqual(solve({"a+b": 5, "a": 5}, "b")["b"], 0)
        self.assertEqual(solve({"ab": 1, "a+b": 2}, "a", "b"), {"ab": 1, "a+b": 2})

    def test_reject_inconsistent_references(self):
        for equations in ({"a": 0, "ab": 2}, {"c": 1, "a+c": 0},
                          {"a+a": 3}, {"aa": 6}, {"ab": 6, "ac": 15, "bc": 9},
                          {"x": False}, {"x": -1}, {"abc": 6, "bca": 9}):
            with self.subTest(equations=equations), self.assertRaises(ValueError):
                solve(equations)
        self.assertEqual(factor_span.root((2**129 + 1) ** 7, 7), 2**129 + 1)
        self.assertEqual(factor_span.ratio({0: Fraction(1, 2), 1: Fraction(-1, 2)},
                                           {0: 18, 1: 8}), Fraction(3, 2))

    def test_connectedness_and_hidden_witnesses(self):
        self.assertEqual(form((X, P, Y), (Y, Q, Z)), form((Y, Q, X), (Z, P, Y)))
        self.assertEqual(form((X, P, Y), (Y, Q, Z)), form((X, ("/", P, Q), Z)))
        self.assertNotEqual(form((X, P, Y), (Y, P, Z)), form((X, ("+", P), Z)))
        self.assertEqual(form((X, P, Y), (X, ("+", P), Y)), form((X, P, Y)))
        self.assertEqual(form((X, P, Y), (X, P, Y)), form((X, P, Y)))
        self.assertEqual(form((X, ("|", P, P), Y)).most_common(1)[0][1], 2)
        self.assertEqual(form((X, ("+", ("|", P, P)), Y)), form((X, ("+", P), Y)))
        self.assertEqual(form((X, ("*", P), A)), form((A, ("^", ("*", P)), X)))
        self.assertNotEqual(form((X, ("*", P), X)), form((A, ("*", P), A)))
        self.assertEqual(form((A, ("*", P), A)), {(): 1})
        self.assertNotEqual(form((X, P, A)), form((X, P, B)))
        self.assertEqual(len(next(iter(form((X, Y, A), (Z, Y, B))))), 1)
        self.assertEqual(len(next(iter(form((X, Y, A), (Z, L, A))))), 2)
        self.assertIsNone(form((X, ("*", ("/", P, Q)), Y)))
        self.assertIsNone(form((X, L, Y), (L, ("*", Q), L)))

    def test_finite_signed_equations(self):
        anchors = ["a", "b", "c", "ab", "ac", "bc"]
        variable = {"a": 0, "b": 1, "c": 2}
        terms = [tuple(sorted(s)) for s in ["", *anchors, "aa", "bb", "cc", "abc"]]
        examples = [{key: prod(row[variable[v]] for v in key) for key in terms}
                    for row in product((0, Fraction(1, 2), 1, 2), repeat=3)]
        checks = 0
        for state in product((None, 0, 1), repeat=len(anchors)):
            given = {tuple(k): n for k, n in zip(anchors, state, strict=True) if n is not None}
            valid = [row for row in examples if all(row[k] == n for k, n in given.items())]
            if not valid:
                with self.assertRaises(ValueError):
                    factor_span.Quotient(terms, given)
                continue
            normalized = factor_span.Quotient(terms, given)
            for i, left in enumerate(terms):
                for right in terms[:i]:
                    merged = not normalized.form({left: 1, right: -1})
                    brute = all(row[left] == row[right] for row in valid)
                    self.assertEqual(merged, brute, (given, left, right))
                    checks += 1
        self.assertGreater(checks, 10000)


    def test_short_proof_guards(self):
        forms = {"x": {(1,): 1}, "y": {(2,): 1, (3,): 2}, "z": {(4,): 1},
                 "xy": {(1, 2): 1, (1, 3): 2}, "xz": {(1, 4): 1}}
        observed = {"y": 5, "z": 7, "xz": 28}
        proof = next(p for k, p in factor_products.short_proofs(forms, observed) if k == "xy")
        self.assertEqual(factor_products.verify(forms, observed, "xy", proof), 20)
        mutated = forms | {"xy": {(1, 2): 1, (1, 3): 1}}
        with self.assertRaises(ValueError):
            factor_products.verify(mutated, observed, "xy", proof)
        for value in (0, 3):
            with self.assertRaises(ValueError):
                factor_products.verify(forms, observed | {"z": value}, "xy", proof)
        with self.assertRaises(ValueError):
            factor_products.separate({"x": 3}, {"x": 4})

    def test_public_equations(self):
        data = parse((EVIDENCE / "equations.json").read_bytes())
        self.assertTrue(data["original_agreement"])
        self.assertFalse(data["conflicts"])
        receipts = data["products"]
        self.assertEqual(data["extra"]["proved"] + data["confirmed_previous"], len(receipts))
        for proof in receipts.values():
            a, b, divisor = proof["inputs"]
            self.assertGreater(divisor, 0)
            self.assertEqual(a * b, divisor * proof["size"])
        tiny = parse((EVIDENCE / "equation-fixtures.json").read_bytes())
        self.assertFalse(tiny["contradictions"])
        for values in tiny["summary"].values():
            self.assertEqual(values["attempts"], 260 * tiny["supported"])
            self.assertLessEqual(values["positive"], values["proved"])
