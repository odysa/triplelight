"""Cross-check the diagonal proof against explicit two-node relations and their bag compositions."""

from itertools import product
from math import prod
import unittest

from . import archived, columns, costs, identity, identity_report, reference
from .identity_check import P, Q
from audit_pack import parse


def query(expression):
    return f"SELECT * WHERE {{ {expression} }}".encode()


def edge(path):
    return identity.parse(query(f"?x1 {path} ?x2"))


def mul(left, right):
    return tuple(sum(left[2 * x + v] * right[2 * v + y] for v in range(2)) for x, y in product(range(2), repeat=2))


def plus(relation):
    # A nonempty shortest walk (including a cycle) uses at most two edges here.
    return tuple(int(a + b > 0) for a, b in zip(relation, mul(relation, relation), strict=True))


def variants(p, q):
    pstar = (1, p[1], p[2], 1)
    qstar = (1, q[1], q[2], 1)
    terms = {P: p, Q: q, P + "*": pstar, Q + "?": qstar, Q + "+": plus(q)}
    for (x, a), (y, b) in product(terms.items(), repeat=2):
        union = tuple(i + j for i, j in zip(a, b, strict=True))
        yield f"({x}|{y})", union
        yield f"({x}/{y})", mul(a, b)
        yield f"({x}|{y})+", plus(union)
        yield f"({x}|{y})?", (1, int(union[1] > 0), int(union[2] > 0), 1)
        yield f"^({x}|{y})", (union[0], union[2], union[1], union[3])


class Identity(unittest.TestCase):
    def test_every_two_label_graph_on_two_active_nodes(self):
        empty = (0, 0, 0, 0)
        weights = {name: edge(name).weight() for name, _ in variants(empty, empty)}
        checked = 0
        for p, q in product(product((0, 1), repeat=4), repeat=2):
            for name, matrix in variants(p, q):
                weight = weights[name]
                self.assertGreaterEqual(min(matrix[0], matrix[3]), weight)
                if p == q == empty:
                    self.assertEqual(sum(matrix), 2 * weight)
                checked += 1
        self.assertEqual(checked, 32_000)

    def test_components_and_optional_suffix(self):
        both = f"({P}*|{Q}?)"
        base = f"?x1 {both} ?x2 . ?x3 {both} ?x4 . ?x1 {both} ?x2 ."
        rule = identity.parse(query(base + f" OPTIONAL {{ ?x2 {Q} ?x3 }}"))
        self.assertEqual(rule.weight(), prod((2, 2, 2)))
        self.assertEqual(rule.components(), (("x3", "x4"), ("x1", "x2")))
        self.assertEqual(rule.lower(5), 200)
        joined = identity.parse(query(base + f" ?x2 ^({P}*) ?x3"))
        self.assertEqual(joined.lower(5), 40)
        self.assertEqual(joined.lower(0), 0)
        with self.assertRaises(ValueError):
            identity.parse(query(base + f" OPTIONAL {{ ?x2 {Q} ?x3 }} ?x2 {P}* ?x3"))

    def test_multiplicity_reset_and_ineligibility(self):
        both = f"({P}*|{P}?)"
        self.assertEqual(edge(f"{both}/{both}").weight(), 4)
        for postfix in ("+", "*", "?"):
            self.assertEqual(edge(both + postfix).weight(), 1)
        self.assertEqual(edge(f"(!{P})*").weight(), 1)
        self.assertEqual(edge("!" + P).weight(), 0)
        for body in (f"?x1 {P}* <http://e/a>", f"?x1 {P}* ?x2 . ?x2 {Q} ?x3", "?x1 ?x2 ?x3"):
            self.assertEqual(identity.parse(query(body)).lower(1000), 0)
        with self.assertRaises(ValueError):
            identity.parse(query("?x1 ?x2* ?x3"))

    def test_conflicts_above_same_cap(self):
        n = costs.ROWS + 100
        batches = {"a": {"k": n}}
        baseline, _ = reference.reconcile(["k"], batches, set())
        sources = archived.Sources(["k"], batches, set(), set(), baseline, {}, {})
        with self.assertRaises(ValueError):
            identity_report.add(sources, {"k": n + 1}, {})
        checked = identity_report.add(sources, {"k": n}, {})
        self.assertEqual(checked.thresholds, {"k"})
        self.assertFalse(sources.thresholds)
        self.assertFalse(sources.evidence)

    def test_published_conservation(self):
        folder = columns.SYNTAX.parent
        raw = parse((folder / "identity.json").read_bytes())
        base = parse((folder / "union.json").read_bytes())
        evidence = raw["evidence"]["identity"]
        self.assertEqual(evidence["weights"], [[1, 15], [2, 2]])
        self.assertEqual(evidence["floors"]["rows"], 19 * evidence["domain"])
        self.assertEqual(evidence["prior"], dict(refusal=16, independent_update=1))
        self.assertEqual(raw["corpus"]["independent_excluded"], 852)
        self.assertEqual(raw["corpus"]["combined_excluded"], base["corpus"]["combined_excluded"])
