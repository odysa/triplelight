"""Competing witnesses for one output cap certify a query only once."""

from collections import Counter
import unittest

from . import archived, columns, costs, identity_report, injection_report, reference, union
from audit_pack import parse
from prepare import digest


class Overlap(unittest.TestCase):
    def test_union_without_adding_bounds_for_a_single_target(self):
        keys = list("abcd")
        n = costs.ROWS + 1
        batches = {"known": {"a": n}}
        baseline, _ = reference.reconcile(keys, batches, set())
        probes = {"b": archived.Witness(n, True, "refusal")}
        original = archived.Sources(keys, batches, set(), set(), baseline, probes, {})
        diagonal = ({"a": n, "b": n}, {})
        extra = ({"a": n, "b": n, "c": n}, {})
        amended = injection_report.add(original, diagonal, extra)
        self.assertEqual(amended.evidence["injection"]["overlap"], 2)
        self.assertEqual(amended.evidence["injection"]["prior"], dict(prior=1, independent_update=1, unresolved=1))
        self.assertEqual(amended.thresholds, set("abc"))
        self.assertFalse(original.thresholds)
        proofs, _ = reference.reconcile(keys, batches, amended.thresholds)
        labels, _, blanks = union.partitions(amended, proofs)
        self.assertEqual(union.coverage(labels, blanks)["independent_excluded"], 3)
        for invalid in (dict(a=n + 1), dict(b=n + 1), dict(z=n), dict(c=True)):
            with self.assertRaises(ValueError):
                injection_report.add(original, diagonal, (invalid, {}))
        with self.assertRaises(ValueError):
            identity_report.add(amended, {"a": n}, {}, name="injection")

    def test_reconcile_public_denominators_and_statuses(self):
        folder = columns.SYNTAX.parent
        raw = (folder / "injection.json").read_bytes()
        self.assertEqual(digest(raw), "b56a00f44af09cc778460e65c235d2bb5fa91696e5869893450da43c5d075fee")
        result = parse(raw)
        prior = parse((folder / "identity.json").read_bytes())
        counts = result["corpus"]
        extra = result["evidence"]["injection"]
        self.assertEqual(result["evidence"]["identity"], prior["evidence"]["identity"])
        self.assertEqual(extra["source"], injection_report.INITIAL)
        self.assertEqual((extra["eligible"], extra["over"], extra["overlap"]), (594, 122, 17))
        self.assertEqual(sum(extra["prior"].values()), extra["over"])
        before = prior["corpus"]
        self.assertEqual(counts["independent_excluded"],
                         before["independent_excluded"] + extra["prior"]["refusal"] + extra["prior"]["unresolved"])
        self.assertEqual(counts["combined_excluded"], before["combined_excluded"] + extra["prior"]["unresolved"])
        self.assertEqual(counts["assigned"], 2658)
        self.assertFalse(result["agreement"]["conflicts"])
        for tag, job in result["attempts"].items():
            self.assertEqual(job["archive_sha256"], prior["attempts"][tag]["archive_sha256"])
            totals = Counter()
            for partition in job["statuses"].values():
                totals.update(partition)
            self.assertEqual(dict(totals), counts["reasons"])
            self.assertFalse(job["disputes"])
            if tag.endswith("-meeting"):
                memory = job["statuses"]["memory_limit"]
                self.assertEqual(sum(memory.values()), 752)
                self.assertEqual(memory["prior"] + memory["independent_update"], 419)
                self.assertEqual(memory["refusal"], 108)
