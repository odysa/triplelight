"""Regression checks for shared resource certificates and RDF parity switches."""
from itertools import combinations, product
from math import prod
from unittest import TestCase

from . import core, finite, parity, replay, telemetry, trial, twins
from ..product_probes import recover


class Exposure(TestCase):
    def test_tied_zeros_and_fresh_access(self):
        rows = {0: (0, 1), 1: (1, 2), 2: (1,), 3: (1, 1, 2)}
        values = {i: 0 for i in rows}
        solved = core.close(rows, {}, values.__getitem__)
        self.assertEqual(solved.exposed, {1})
        self.assertEqual(solved.skipped, (0, 1, 3))
        self.assertEqual(solved.paid, {2: 0})
        self.assertEqual(core.needed([frozenset(s) for s in rows.values()], frozenset()), {1})
        self.assertEqual(recover(rows, solved.paid), values)

    def test_stall_and_single_remaining_factor(self):
        path = {0: (0, 1), 1: (1, 2), 2: (2, 3)}
        status = core.close(path, {}, lambda _: 0)
        self.assertEqual(status.exposed, {1, 2})
        self.assertEqual(status.open, (0, 2))
        self.assertEqual(core.close(path, {0: 0, 1: 0}, lambda _: 0).paid, {2: 0})
        self.assertEqual(core.close(path, {0: 1, 1: 0}, lambda _: 0).skipped, (2,))
        with self.assertRaisesRegex(ValueError, "contradictory signs"):
            core.Shapes(path, {0: 1, 1: 0, 2: 1})
        with self.assertRaisesRegex(ValueError, "already exposed"):
            core.Shapes(path, {1: 0}).avoid(1, 1)

    def test_twin_blockers(self):
        yes = [(1, -2, -1), (-1, 2, 2)]
        no = [(x, y, y) for x in (1, -1) for y in (2, -2)]
        for clauses in (yes, no):
            graph = twins.construct(clauses)
            known = twins.zero_history(graph.pairs)
            expected = {0, 1} if clauses == yes else {1}
            tested = core.Shapes(graph.pairs, known)
            self.assertEqual(tested.avoidable().keys(), expected)
            self.assertTrue(all(min(pair) >= 2 for i, pair in graph.pairs.items() if i in known))
            self.assertEqual(finite.reduction(clauses)["sat"], clauses == yes)
            with self.assertRaisesRegex(ValueError, "activation budget"):
                core.Shapes(graph.pairs, known).avoidable(budget=0)
        with self.assertRaisesRegex(ValueError, "3-CNF"):
            twins.construct([(1, 2)])

    def test_direct_signature_grid(self):
        checked = finite.catalog(4, list(combinations(range(4), 2)))
        self.assertEqual(checked["stats"]["universal"], 51)
        self.assertEqual(checked["stats"]["transcripts"], 3191)

    def test_omission_on_repeated_powers(self):
        group = {0: (0, 0, 1), 1: (1, 2, 2), 2: (0, 0, 2), 3: (3, 1, 1), 4: (0, 1, 2, 3)}
        for hidden in product((0, 3), repeat=4):
            values = {k: prod(hidden[i] for i in s) for k, s in group.items()}
            candidates, _ = replay.options(group, {}, values, {k: k+1 for k in group})
            for proof in candidates.values():
                self.assertEqual(recover(group, proof), values)


class FixedPrefixes(TestCase):
    def test_all_marginals_and_distinct_inputs(self):
        first = parity.graph(3, set())
        digest = parity.prefixes(first)
        inputs = set()
        for mask in range(8):
            signs = {i for i in range(3) if mask >> i & 1}
            triples = parity.graph(3, signs)
            inputs.add(tuple(triples))
            self.assertEqual(parity.prefixes(triples), digest)
        self.assertEqual(len(inputs), 8)
        self.assertNotEqual(parity.prefixes(first[:-1]), digest)

    def test_equivalent_positive_orders(self):
        baseline = parity.suites()
        reordered = parity.suites(bind_first=True)
        for before, after in zip(baseline, reordered, strict=True):
            self.assertEqual(before[1], after[1])
            self.assertNotEqual(before[-1]["requests_sha256"], after[-1]["requests_sha256"])
            self.assertEqual(before[-1]["expected"], after[-1]["expected"])

    def test_published_records(self):
        report = telemetry.compare(trial.HERE / "trace.json.gz", trial.HERE)
        for mode in telemetry.MODES:
            self.assertEqual(report["transitions"][mode], {"empty->empty": 354, "unbound->eligible": 780})
        for arm in report["traces"].values():
            self.assertEqual(len({m["structural"] for m in arm.values()}), 1)
