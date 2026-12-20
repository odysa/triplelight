"""Independent tiny-graph bag evaluation and checks on the redacted refusal ledger."""
from copy import deepcopy
import gzip
from itertools import product
import random
import unittest

import corpus_memory as report
import corpus_memory_bound as bound
from corpus_memory_index import Index, ORDERS, prefix
from corpus_memory_shapes import mandatory, path
from corpus_pack import RESULTS, digest, encoded, parse
from prepare import Case


def index(graph):
    def exchange(command, order, *args):
        if command == "iri":
            return {"<urn:p>": 10, "<urn:q>": 11, "<urn:c>": 12}[order]
        key = args if command == "count" else args[:-1]
        permutation = ORDERS[order]
        hits = [tuple(edge[i] for i in permutation) for edge in graph
                if all(edge[i] == value for i, value in zip(permutation, key))]
        if command == "count":
            return len(hits)
        return min((t[len(key)] for t in hits if t[len(key)] >= args[-1]), default=None)

    return Index(exchange)


def bag(graph, atoms, initial=None):
    """Literal nested-loop binding extension, independent of key order and support formulas."""
    rows = [{} if initial is None else initial]
    for atom in atoms:
        next_rows = []
        for row in rows:
            for edge in graph:
                candidate = row.copy()
                if all((candidate.setdefault(k, v) if isinstance(k, str) else k) == v
                       for k, v in zip(atom, edge, strict=True)):
                    next_rows.append(candidate)
        rows = next_rows
    return rows


def graphs():
    domain = list(product((1, 2), (10, 11), (1, 2)))
    for mask in range(1 << len(domain)):
        yield {e for n, e in enumerate(domain) if mask >> n & 1}


class Certificates(unittest.TestCase):
    def test_all_tiny_binary_graphs_include_repeated_variables_and_disconnected_factors(self):
        for graph in graphs():
            db = index(graph)
            for atoms in [
                (("x", 10, "x"),),
                (("x", 10, "y"), ("z", 11, "w")),
                (("x", 10, "y"), ("z", 11, "x")),
                (("x", 10, "y"), ("y", 11, "x")),
                (("x", 10, 1), (1, 11, "x"), ("z", 10, "w")),
                (("x", 10, "y"), ("x", 10, "y")),
                (("x", "p", 1), ("x", 11, "z")),
            ]:
                n = len(bag(graph, atoms))
                for rounds in (0, 1, 5):
                    witness = bound.witness(db, atoms, rounds)
                    self.assertLessEqual(bound.lower(witness), n)
                    if witness["exact"]:
                        self.assertEqual(bound.lower(witness), n)

    def test_optional_inner_or_mandatory_is_a_lower_bound_even_with_reused_variables(self):
        sample = Case("opts", 1, b"SELECT * WHERE { ?x1 <urn:p> ?x2 . "
                      b"OPTIONAL { ?x1 <urn:q> ?x3 . } OPTIONAL { ?x3 <urn:p> ?x2 . } }")
        for graph in graphs():
            db = index(graph)
            choices, optional, shape, _ = mandatory(sample, db.resolve)
            proof = bound.centers(db, choices, optional, shape["paths"])
            rows = bag(graph, choices[0])
            for atom in optional:
                rows = [ext for row in rows for ext in (bag(graph, [atom], row) or [row])]
            self.assertFalse(proof["exact"])
            self.assertLessEqual(bound.lower(proof), len(rows))

    def test_one_edge_witnesses_require_other_sequence_factors_to_be_nullable(self):
        self.assertEqual(path("(<urn:p>/<urn:q>)").edges, ())
        self.assertEqual(path("(<urn:p>/(<urn:q>)*)").edges, (("<urn:p>", False),))
        self.assertTrue(path("(!<urn:p>)*").nullable)
        self.assertFalse(path("(<urn:p>)+").nullable)
        self.assertEqual(path("^(<urn:p>|^<urn:q>)").edges, (("<urn:p>", True), ("<urn:q>", False)))
        with self.assertRaises(ValueError):
            path("(<urn:p>/UNKNOWN)")
        with self.assertRaises(ValueError):
            mandatory(Case("opts", 1, b"SELECT * WHERE { ?x1 <urn:p> ?x2 . FILTER (false) }"),
                      lambda _: 1)
        # A derived one-key seek could read a complete group.
        self.assertIsNone(prefix((1, "p", "o"), "o"))
        self.assertIsNone(prefix(("s", "p", 2), "p"))

    def test_correlated_witness_is_monotone_and_never_exceeds_an_independent_bag(self):
        rng = random.Random(352)
        atoms = (("x",10,"i"), ("y",10,"j"), ("z",10,"k"), ("q",11,"i"),
                 ("v",11,"j"), ("w",11,"k"), ("w",11,"out"),
                 ("v",12,"x"), ("w",12,"y"), ("w",12,"z"))
        domain = list(product((1,2), (10,11,12), (1,2)))
        for _ in range(96):
            graph = {edge for edge in domain if rng.randrange(3)}
            expected = len(bag(graph, atoms))
            for cap in (0, 3, 100_000):
                trace = bound.triangle(index(graph), atoms, cap)
                prior = 0
                for limit in (1, 2, 256):
                    result = bound.replay(trace, limit, len(graph), cap)
                    self.assertLessEqual(prior, result["lower"])
                    self.assertLessEqual(result["lower"], expected)
                    self.assertLessEqual(result["diagonal"], expected)
                    prior = result["lower"]
                if expected <= cap:
                    # Even an exhaustive search uses a subset of possible left role bindings.
                    self.assertLessEqual(prior, cap)
        with self.assertRaises(ValueError):
            bound.triangle(index(set()), atoms[::-1])


class RefusalLedger(unittest.TestCase):
    folder = RESULTS / "crj-corpus"

    @classmethod
    def setUpClass(cls):
        cls.raw = gzip.decompress((cls.folder / "memory/proofs.json.gz").read_bytes())
        cls.evidence = parse(cls.raw)

    def test_complete_receipt_and_ablation(self):
        self.assertEqual(digest(self.raw), "7fb2e236844025e08d584137d75969c49fe5f5bfec0239b90312e12462cc219b")
        outcome = report.report(self.folder)
        self.assertEqual(encoded(outcome), (self.folder / "memory/summary.json").read_bytes())
        self.assertEqual((outcome["denominator"], outcome["over"]), (752, 411))
        self.assertEqual(outcome["labels"]["multiple_bgps/171"], "exact_empty")
        self.assertEqual(outcome["motif_ablation"]["256"]["lower"], 100135)
        self.assertLess(outcome["motif_ablation"]["64"]["lower"], report.CAP)

    def test_no_duplicate_centers_or_untyped_early_stops(self):
        trace = deepcopy(self.evidence["motif"])
        trace["events"].insert(0, deepcopy(trace["events"][0]))
        with self.assertRaises(ValueError):
            bound.replay(trace, 256, report.TRIPLES)
        trace = deepcopy(self.evidence["motif"])
        trace["events"][0][4] = [1]
        with self.assertRaises(ValueError):
            bound.replay(trace, 256, report.TRIPLES)
        with self.assertRaises(ValueError):
            report.check_factors(dict(factors=[True], exact=True), 1)
        with self.assertRaises(ValueError):
            report.check_factors(dict(factors=[10], exact=True, private="redact"), 1)
        proof = deepcopy(self.evidence["proofs"]["paths/155"])
        proof["bounded"]["exact"] = True
        with self.assertRaises(ValueError):
            report.classify("paths/155", proof, 0, None, 0)
