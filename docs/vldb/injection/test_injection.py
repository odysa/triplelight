"""Direct witness checks, weakened-rule mutations and corpus commitment arithmetic."""
from dataclasses import replace
import unittest

from . import bounds, embedding, grammar, mutations, optional, scope_risk, separator, tiny, transfer
from .grammar import Clause, edge
from .embedding import Embedding, Facts
from ..cardinality.capture import canonical
from audit_pack import parse
from prepare import Case, digest

X, Y, Z, V, A, B, P, Q, R = (term.encode() for term in (
    mutations.X, mutations.Y, mutations.Z, mutations.L, mutations.A, mutations.B,
    mutations.P, mutations.Q, mutations.R))
EMPTY = dict(expected_subjects=0, expected_triples=0)


def chain(*atoms):
    return Clause(tuple(edge(*triple) for triple in atoms))


def single(body):
    return grammar.read(Case("paths", 1, b"SELECT * WHERE { " + body + b" }"))


def claims(*pairs):
    data = {str(i): (q,) for i, (q, _) in enumerate(pairs)}
    numbers = {str(i): n for i, (_, n) in enumerate(pairs)}
    return transfer.Index(data, numbers, EMPTY)


class Witness(unittest.TestCase):
    def test_injection(self):
        source = Facts(chain((X, P, Y), (X, Q, B)))
        target = chain((V, P, Z))
        [proof] = embedding.match(target, source, False)
        embedding.verify(target, source, proof)
        self.assertEqual(dict(proof.terms), {V: X, Z: Y})
        with self.assertRaisesRegex(ValueError, "lost witness"):
            embedding.verify(chain((V, Q, B)), source, Embedding(((V, X),), ()))
        with self.assertRaisesRegex(ValueError, "duplicate"):
            embedding.verify(target, source, replace(proof, terms=proof.terms * 2))
        with self.assertRaisesRegex(ValueError, "unproved"):
            embedding.verify(chain((Z, P, V)), source, proof)

    def test_lexical_identity_and_repetition(self):
        source = Facts(chain((X, P, B)))
        for atom in ((V, Q, B), (V, P, V), (V, P, b"<urn:else:b>"), (B, P, V)):
            self.assertEqual(list(embedding.match(chain(atom), source, False)), [])
        for term in (b"_:b", b'"1"', b'"01"^^<urn:integer>', b"?h0", b"<relative>"):
            with self.assertRaises(ValueError):
                grammar.legal(term)
        with self.assertRaisesRegex(ValueError, "projection"):
            grammar.read(Case("paths", 1, b"SELECT DISTINCT * WHERE { ?x0 <urn:p> ?x1 }"))

    def test_omissions(self):
        trials = {"skipped-arm": ((1,),), "nested-conflict": ((0,),), "two-omissions": ((1,),)}
        for name, _, a, b, _, _ in mutations.examples():
            if name in trials:
                [source] = grammar.read(Case("multiple_bgps", 1, a.encode()))
                [target] = grammar.read(Case("opts", 1, b.encode()))
                self.assertIsNone(embedding.selected_atoms(target, trials[name]))
                self.assertEqual(list(embedding.match(target, Facts(source), True)), [])
                with self.assertRaisesRegex(ValueError, "unsafe OPTIONAL"):
                    embedding.verify(target, Facts(source), Embedding((), trials[name]))
        root = Clause((edge(A, P, X),), (chain((B, Q, X)), chain((A, P, Y))))
        self.assertEqual(optional.skeleton(root, (1,)), chain((A, P, X), (A, P, Y)))
        self.assertIsNone(embedding.selected_atoms(root, ((0, 0),)))
        self.assertIsNone(embedding.selected_atoms(root, ((1,), (0,))))

    def test_endpoint_identity(self):
        index = transfer.Index({}, {}, dict(expected_subjects=3, expected_triples=6))
        for text, n in ((b"<urn:absent> <urn:p>* ?x0", 1), (b"?x0 <urn:p>* ?x0", 3),
                        (b"?x0 <urn:p>+ ?x0", 0), (b"?x0 ?x1 ?x2", 6),
                        (b"?x0 ?x1 ?x2 . ?x1 <urn:p>* ?x1", 0),
                        (b"?x0 (<urn:p>/<urn:p>)* ?x1", 3),
                        (b"?x0 (<urn:p>/<urn:p>)+ ?x1", 0)):
            self.assertEqual(index.derive("target", single(text))["combined"].lower, n)
        [mixed] = single(b"?x0 ?x1 ?x2 . ?x1 <urn:p>* ?x1")
        self.assertFalse(transfer.safe_path_source(mixed))
        [forced] = single(b"?x1 ?x1 ?x2 . ?x1 <urn:p>* ?x1")
        self.assertTrue(transfer.safe_path_source(forced))

    def test_path_relations(self):
        direct = chain((X, P, Y))
        index = claims((direct, 3))
        for form, n in ((P, 3), (b"(" + P + b"|" + P + b")", 6),
                        (b"(" + P + b"|" + P + b")+", 3), (b"^" + P, 3),
                        (b"!" + P, 0), (Q + b"+", 0)):
            self.assertEqual(index.derive("target", single(X + b" " + form + b" " + Y))["paths"].lower, n)
        [via] = single(A + b" " + P + b"/" + Q + b" " + X + b" . " + X + b" " + R + b" " + B)
        self.assertEqual(via.names, {X, b"?h0"})
        self.assertFalse(list(embedding.match(chain((X, R, B)), Facts(via), False)))
        [target] = single(A + b" (" + P + b"|" + Q + b")+ " + X)
        self.assertFalse(list(embedding.match(target, Facts(via), False)))
        self.assertTrue(list(embedding.match(target, Facts(chain((A, P, B), (B, Q, Y))), False)))
        self.assertEqual(embedding.connect([(A, B), (B, A)]), {(A, A), (A, B), (B, A), (B, B)})

    def test_partition_and_product(self):
        index = claims((chain((X, P, A)), 2), (chain((X, P, B)), 5), (chain((A, P, Y)), 1))
        row = index.solve("target", chain((X, P, Y)))
        self.assertEqual((row["direct"].lower, row["partition"].lower), (5, 7))
        # Reusing a witness for a variable-disjoint factor gives a Cartesian product.
        index = claims((chain((X, P, A)), 2))
        independent = chain((X, P, A), (Y, P, A))
        dependent = chain((X, P, A), (X, P, A))
        self.assertEqual(index.solve("target", independent)["product"].lower, 4)
        self.assertEqual(index.solve("target", dependent)["product"].lower, 2)
        self.assertEqual(index.solve("0", independent)["product"].lower, 0)

    def test_separator(self):
        index = claims((chain((X, P, A)), 2), (chain((A, Q, Z)), 3),
                       (chain((X, P, B)), 7), (chain((B, Q, Z)), 11))
        group = chain((X, P, Y), (Y, Q, Z))
        self.assertEqual(separator.solve(index, group, "target").lower, 2 * 3 + 7 * 11)
        self.assertEqual(separator.solve(index, group, "0").lower, 7 * 11)
        self.assertEqual(separator.solve(index, group, "target", maximum=1), transfer.NONE)

    def test_finite(self):
        values = tiny.check(limit=5)
        self.assertEqual(values["conflicts"], [])
        self.assertEqual(values["totals"]["tests"], 5 * 55 * 9)

    def test_exposure(self):
        anchor = chain((X, P, A))
        tail = chain((X, Q, Y))
        pair = Clause(anchor.required, (tail,))
        repeated = Clause(anchor.required, (tail, pair))
        self.assertTrue(scope_risk.self_join(repeated))
        self.assertEqual(list(grammar.exposed(repeated)), [False, True, False])
        changed = Clause(anchor.required, (chain((X, R, Y)), pair))
        self.assertFalse(scope_risk.self_join(changed))
        self.assertTrue(any(grammar.exposed(changed)))
        evidence = parse((bounds.EVIDENCE / "scope-topology.json").read_bytes())
        self.assertEqual(evidence["summary"], dict(originals=498, right_operands=1291,
                                                  possible_exposures=1, self_idempotent=1,
                                                  prior_exact=1, prior_rows=192))
        counts = parse((bounds.EVIDENCE / "initial.json").read_bytes())
        self.assertEqual(evidence["possible_sha256"], counts["nested"]["exposure_sha256"])
        self.assertEqual(evidence["finite"], dict(bags=19683, equal=35, graphs=260, rows=320))

    def test_anchors(self):
        evidence = bounds.EVIDENCE
        summary = parse((evidence / "initial.json").read_bytes())
        size, data, _, pins = bounds.inputs()
        self.assertEqual((len(size), len(data), pins), (summary["exact"], summary["known"], summary["ref"]))
        self.assertEqual(summary["syntax_sha256"], digest((evidence / "shape.json").read_bytes()))
        self.assertEqual(summary["violations"], 0)
        self.assertEqual(summary["disputes_sha256"], digest(canonical([])))
        steps = summary["lower_bounds"]
        self.assertEqual([steps[k]["above"] for k in bounds.LAYERS],
                         [17, 88, 97, 98, 98, 122, 122, 122, 122, 122])
        self.assertEqual(summary["certified"] + steps["best"]["above"], 940)
        self.assertEqual(steps["best"]["over_sha256"], steps["product"]["over_sha256"])
        self.assertEqual(summary["exact_controls"]["best"], 321)
        self.assertEqual(summary["nested"]["possible_scope_conflicts"], 1)
        self.assertEqual(sum(steps["best"]["family"].values()), 122)
        self.assertEqual(summary["original"] - summary["known"], 594)
        self.assertEqual(summary["extra_checks"]["best"], dict(improved=9, lower=0, additional=0))
        tiny_record = parse((evidence / "tiny.json").read_bytes())
        self.assertEqual(tiny_record["totals"], dict(graphs=260, targets=14300, tests=128700))
        self.assertEqual(tiny_record["conflicts"], [])
