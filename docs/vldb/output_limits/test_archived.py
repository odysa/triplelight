"""Check the additive public ceiling and later recovery controls, including overlapping and conflicting evidence."""

from dataclasses import replace
import unittest

from ..full_logs import Attempt
from . import archived, columns, costs, recoveries, reference, union
from audit_pack import parse
from factor_diagnostic import encoded


class Projection(unittest.TestCase):
    def test_independent_prior_disputes_and_snapshot_control(self):
        limit = costs.ROWS
        labels = list("abcdefghij")
        previous = dict(a=limit + 1, b=0, c=17, d=limit, e=3)
        batches = {"historical": previous, "added": dict(f=limit + 9, j=limit + 2)}
        baseline, _ = reference.reconcile(labels, {"historical": previous}, {"g"})
        current, _ = reference.reconcile(labels, batches, {"g"})
        probes = {
            "a": archived.Witness(limit + 1, True, "control"),
            "b": archived.Witness(1, False, "refusal"),
            "c": archived.Witness(16, True, "control"),
            "g": archived.Witness(limit, True, "refusal"),
            "h": archived.Witness(limit + 1, False, "refusal"),
            "i": archived.Witness(limit + 1, True, "control"),
        }
        data = archived.Sources(labels, batches, {"g"}, set("ej"), baseline, probes, {})
        assignment, alignment, disallowed = union.partitions(data, current)
        self.assertEqual([k for k, v in assignment.items() if v == "conflict"], list("bcg"))
        self.assertEqual(alignment["control"], dict(conflict=1, consistent=1, probe_only=1))
        self.assertEqual(disallowed, set("ej"))
        counts = union.coverage(assignment, disallowed)
        self.assertEqual(counts["reasons"], dict(prior=1, independent_update=2, conflict=3, control=1,
                                                refusal=1, blank=1, within_rows=1))
        self.assertEqual((counts["independent_excluded"], counts["combined_excluded"]), (3, 5))
        self.assertEqual((counts["independent_comparison_ceiling"], counts["combined_comparison_ceiling"]), (6, 4))

    def test_observed_count_cannot_upgrade_a_lower_bound(self):
        assignment = dict(a="unresolved", b="prior", c="refusal")
        proofs, _ = reference.reconcile(list(assignment), {}, {"b"})
        probes = {"b": archived.Witness(costs.ROWS + 3, True, "control")}
        rows = [Attempt("a", "oversized_rows", costs.ROWS + 1, 3, None),
                Attempt("b", "oversized_rows", costs.ROWS + 2, 4, None),
                Attempt("c", "memory_limit", None, 5, None)]
        result = union.prices(rows, assignment, proofs, probes)
        self.assertEqual(result["unconfirmed"], dict(available=1, above_cap=1))
        self.assertEqual(result["disputes"], dict(probe=1))
        self.assertEqual(result["native"], dict(unverified=1, above_threshold=1, no_size=1))
        self.assertEqual(result["wall_ns"]["memory_limit"], dict(refusal=5))
        self.assertEqual(union.coverage(assignment, set())["combined_excluded"], 2)
        with self.assertRaises(ValueError):
            union.prices([replace(r, case="a") for r in rows], assignment, proofs, probes)

    def test_rescue_validation_includes_other_attempts(self):
        bags = {"a": ("verified", [1, "a"]), "b": ("verified", [2, "b"])}
        rows = [dict(id="a", status="ok", typed=[1, "a"]), dict(id="a", status="timeout"),
                dict(id="b", status="ok", typed=[2, "b"])]
        recovered, record = recoveries.group_status(rows, bags, {"a"})
        self.assertEqual(recovered, {"a"})
        self.assertEqual(record["statuses"], {"ok": 2, "timeout": 1})
        self.assertEqual(record["selected"], {"a": {"ok": 1, "timeout": 1}})
        rows[-1]["typed"] = [2, "other"]
        with self.assertRaises(ValueError):
            recoveries.group_status(rows, bags, {"a"})


class Receipts(unittest.TestCase):
    def test_public_archive(self):
        source, probes, identity = archived.read_probes()
        table = parse(columns.SYNTAX.with_name("union.json").read_bytes())
        self.assertEqual(identity, {k: table["evidence"][k] for k in identity})
        self.assertEqual(len(source), 10)
        self.assertEqual(len(probes), 752 + 588)
        self.assertEqual(sum(p.lower > costs.ROWS for p in probes.values() if p.method == "control"), 96)
        self.assertEqual(table["corpus"]["independent_excluded"], 836)
        self.assertEqual(table["corpus"]["combined_excluded"], 998)
        self.assertEqual(table["corpus"]["combined_comparison_ceiling"], 1631)
        for tag, job in table["attempts"].items():
            self.assertEqual(sum(sum(s.values()) for s in job["statuses"].values()), 2658)
            self.assertFalse(job["disputes"])
            self.assertEqual(job["statuses"]["memory_limit"]["unresolved"], 236)
            if "-ids-" in tag:
                self.assertEqual(job["unconfirmed"], {"above_cap": 157, "available": 174})

    def test_all_seven_witnesses(self):
        checked = recoveries.replay()
        self.assertEqual(encoded(checked), columns.SYNTAX.with_name("recoveries.json").read_bytes())
        self.assertEqual((checked["standard"], checked["wider_only"], checked["unresolved"]), (6, 1, 0))
        self.assertEqual((checked["standard_rows"], checked["wider_only_rows"]), (17490, 183))
        self.assertEqual([s["assigned"] for s in checked["schedules"].values()], [240, 24, 240, 24])
