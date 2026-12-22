"""Verify disjoint increments and recheck every prior path control before admitting sizes."""

import unittest

from . import costs, path_union as merge


class Cohorts(unittest.TestCase):
    def setUp(self):
        self.roster = dict(controls=["u", "v"], focus=["x", "y", "z"], secondary=["a", "b"],
                           roster=list("uvxyzab"))
        self.proofs = {k: costs.Proof("typed", n, False) for k, n in (("u", 2), ("v", 0))}
        self.groups = dict(primary=dict(u=2, y=1), repeat=dict(v=0, x=1 << 48), secondary=dict(b=0))

    def test_partition(self):
        result = merge.stages(self.roster, self.proofs, self.groups)
        self.assertEqual([r[1] for r in result], [list("xyz"), list("xz"), list("ab")])
        self.assertEqual([r[2] for r in result], [dict(y=1), dict(x=1 << 48), dict(b=0)])
        self.assertEqual([r[3] for r in result], [1, 1, 0])
        self.assertEqual(self.roster["focus"], list("xyz"))

    def test_wrong_cohort_replay_or_type(self):
        for patch in [
            dict(primary=dict(u=2, y=True)), dict(primary=dict(u=2, a=1)),
            dict(primary=dict(u=2, y=-1)), dict(primary=dict(u=2, y=1.0)),
            dict(primary=dict(u=1)), dict(repeat=dict(v=1)), dict(repeat={}),
            dict(repeat=dict(v=0, y=1)), dict(repeat=dict(v=0, a=2)),
            dict(secondary=dict(n=2)), dict(secondary=dict(z=1)), dict(retry={})
        ]:
            with self.assertRaises(ValueError):
                merge.stages(self.roster, self.proofs, self.groups | patch)
        with self.assertRaises(ValueError):
            merge.stages(dict(self.roster, focus=list("xyzu")), self.proofs, self.groups)
        with self.assertRaises(ValueError):
            merge.stages(self.roster, self.proofs, dict(primary={}, repeat={}, secondary=dict(u=2, v=0)))

    def test_verified_control_widths(self):
        roster, groups = merge.register()
        for phase, values in groups.items():
            controls = len(values.keys() & set(roster["controls"]))
            self.assertEqual((controls, len(values) - controls, merge.digest(merge.canonical(values))),
                             merge.SIZES[phase])

    def test_frozen_delivery_denominators(self):
        from . import columns
        from audit_pack import parse
        from factor_diagnostic import encoded

        raw = columns.SYNTAX.with_name("paths-extended.json").read_bytes()
        self.assertEqual(merge.digest(raw), "204baca3d01e5285556e4ef908f1873e91c40bff761a5b535865785b35b87444")
        record = parse(raw)
        summary = record["cumulative"]
        parent = merge.BASE
        for phase, assigned, examined, independent, combined, unknown in [
            ("primary", 306, 230, 1164, 1198, 238),
            ("repeat", 76, 69, 1196, 1230, 199),
            ("secondary", 151, 85, 1216, 1246, 176),
        ]:
            stage = record["stages"][phase]
            self.assertEqual(stage["corpus"]["assigned"], 2658)
            self.assertEqual(stage["corpus"]["independent_excluded"], independent)
            self.assertEqual(stage["corpus"]["combined_excluded"], combined)
            self.assertEqual(stage["delivery"]["unresolved"], unknown)
            evidence = summary["evidence"]["path_" + phase]
            self.assertEqual((evidence["assigned"], evidence["examined"]), (assigned, examined))
            self.assertEqual(evidence["parent"], parent)
            self.assertEqual(evidence["receipt"]["failed_heap_credit"], 0)
            self.assertIs(evidence["receipt"]["diagnostic"], True)
            parent = stage["summary"]
        self.assertEqual(merge.digest(encoded(summary)), parent)
        self.assertEqual(summary["delivery"]["all"]["exact"]["checked"], 2380)
        self.assertEqual(summary["delivery"]["all"]["threshold"]["checked"], 102)
        for label, job in summary["attempts"].items():
            self.assertFalse(job["disputes"])
            self.assertEqual(job["native"].get("mismatch", 0), 0)
            if label.endswith("-meeting"):
                self.assertEqual(job["statuses"]["memory_limit"],
                                 dict(prior=344, independent_update=231, refusal=30, unresolved=135,
                                      within_rows=11, blank=1))
