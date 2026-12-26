from collections import Counter
import unittest

from bench.vldb.wdbench import gap_audit as audit, gap_bounds as replay
from docs.vldb.injection.grammar import Clause, edge
from docs.vldb.output_limits import archived, reference
from docs.vldb.output_limits.costs import Proof, ROWS


class DistinctEvidence(unittest.TestCase):
    def test_source_variables_must_be_recoverable(self):
        def clause(*atoms):
            return (Clause(tuple(atoms)),)

        atom = edge(b"?a", b"p", b"o")
        queries = dict(s=clause(atom), t=clause(edge(b"?x", b"p", b"?y")))
        proofs = dict(s=Proof("hdt", ROWS + 1, False), t=Proof("unknown", None, False))
        self.assertEqual(replay.injections(queries, proofs), {"t": dict(source="s", lower=ROWS + 1)})
        queries["s"] = clause(atom, edge(b"?a", b"q", b"?hidden"))
        self.assertEqual(replay.injections(queries, proofs), {})
        queries["s"] = clause(atom)
        proofs["s"] = Proof("threshold", None, True)
        self.assertEqual(replay.injections(queries, proofs), {})
        proofs["s"] = Proof("hdt", ROWS, False)
        self.assertEqual(replay.injections(queries, proofs), {})

    def test_preserve_independent_and_existing_snapshot_reasons(self):
        keys = list("abcd")
        batches = {"hdt": {"a": 2 * ROWS, "b": 0}}
        baseline, _ = reference.reconcile(keys, batches, set())
        probes = {"c": archived.Witness(2 * ROWS, True, "refusal")}
        prior = archived.Sources(keys, batches, set(), set(), baseline, probes, {})
        final, extra = replay.with_snapshot(prior, {"a": ROWS + 1, "c": ROWS + 1, "d": ROWS + 1})
        self.assertEqual(extra, ["d"])
        self.assertEqual(prior.thresholds, final.thresholds)
        self.assertNotIn("d", prior.probes)
        self.assertIs(final.probes["c"], prior.probes["c"])
        self.assertFalse(final.probes["d"].exact)
        for invalid in ({"a": 3 * ROWS}, {"b": ROWS + 1}, {"c": 3 * ROWS}, {"d": ROWS}, {"e": ROWS + 1}):
            with self.assertRaises(ValueError):
                replay.with_snapshot(prior, invalid)

    def test_release_reconciles_both_provenances(self):
        ledger = audit.parse((audit.rescore.RESULTS / "wd-output-limits/coverage-bounds.json").read_bytes())
        prior = audit.parse((audit.rescore.RESULTS / "wd-output-limits/wildcard.json").read_bytes())
        self.assertEqual(ledger["before"], prior["cumulative"]["corpus"])
        states = audit.schedules(None)
        _, sizes, _, _ = audit.independent(list(states))
        derived, native = ledger["independent_additions"], ledger["snapshot_additions"]
        self.assertTrue(derived.keys().isdisjoint(native))
        self.assertEqual((len(derived), len(native)), (8, 11))
        for key, witness in derived.items():
            self.assertEqual(sizes[witness["source"]].exact, witness["lower"])
            self.assertGreater(witness["lower"], ROWS)
            self.assertNotIn("verified_match", states[key])
        panel = audit.packed_panel()[2]["cases"]
        for key, value in native.items():
            self.assertEqual(panel[key]["at_least"], value)
            self.assertGreater(value, ROWS)
            self.assertEqual(set(states[key]), {"unsupported/memory_limit"})
        reasons = Counter()
        for family in ledger["families"].values():
            reasons.update(family)
        self.assertEqual(reasons, ledger["after"]["reasons"])
        self.assertEqual(sum(reasons.values()), len(states))
        self.assertEqual(
            ledger["after"]["independent_excluded"], ledger["before"]["independent_excluded"] + len(derived)
        )
        self.assertEqual(
            ledger["after"]["combined_excluded"],
            ledger["before"]["combined_excluded"] + ledger["prior"]["unresolved"] + len(native),
        )
