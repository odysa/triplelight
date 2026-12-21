"""Receipt mutation tests. Generated blocks and reusable workers have distinct checks."""
import copy
import unittest

from . import mask_locations, mask_report, mask_wdreport
from .mask_capture import DIRECTORY
from .linked_dispatch import lines, read_ledger


class MaskReplay(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.header, *cls.rows = lines(DIRECTORY / "runs.jsonl")

    def test_controls_and_critical_witness(self):
        r = mask_report.verify(self.header, self.rows)
        self.assertEqual((r["attempts"], r["verified"]), (3150, 3150))
        self.assertEqual((r["audit_attempts"], r["diagnostics_per_cell"]), (150, 20))
        worst = r["structure"]["regret-bound"]["arms"]
        self.assertEqual(worst["mask-interleave"]["total"]-worst["certified"]["total"], 493)
        self.assertLess(worst["mask-prefix"]["total"], worst["mask-interleave"]["total"])
        partial = r["structure"]["eager-resume"]["arms"]
        self.assertEqual(partial["mask-eager"]["weight_chunks"], 15)

    def test_bad_probe_spend_and_impossible_sign_choice(self):
        i = next(i for i, row in enumerate(self.rows)
                 if row["arm"] == "mask-interleave" and row["id"] == "regret-bound")
        for delta in (dict(weight_reads=491), dict(weight_chunks=True), dict(index_words=31),
                      dict(complement=not self.rows[i]["complement"])):
            rows = self.rows.copy()
            rows[i] = rows[i] | delta
            with self.assertRaises(ValueError):
                mask_report.verify(self.header, rows)


class MaskLocations(unittest.TestCase):
    def test_whole_excess_family_matches_every_counter_and_the_minimax_witness(self):
        summary = mask_locations.report(DIRECTORY / "locations.jsonl")
        self.assertEqual(summary["verified"], 4320)
        self.assertEqual([summary["groups"]["32"][a]["max_regret"] for a in mask_locations.ARMS],
                         [0, 494, 495, 493])

    def test_signed_ranks_agree_with_the_completion_oracle_at_switch_points(self):
        for m, heavy in [(4, 4), (4, 126), (32, 1), (32, 30), (32, 43), (32, 45), (32, 1022)]:
            counts, charges = mask_locations.ranks(m, heavy)
            w = mask_locations.mask_model.obstruction(m, heavy)
            for arm, expected in zip(mask_locations.ARMS, charges, strict=True):
                plan, data = mask_report.prediction(w, arm)
                self.assertEqual((plan.complement, plan.no, plan.yes), (counts[3], counts[10], counts[11]))
                self.assertEqual([data["weight_reads"], data["weight_chunks"]], expected)


class MaskWD2(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ledger = read_ledger(DIRECTORY / "wdbench.jsonl")

    def test_held_out_control_and_eager_prediction(self):
        r = mask_wdreport.verify(self.ledger)
        self.assertEqual((r["attempts"], r["verified"], r["sentinels"]), (55, 55, 5))
        self.assertEqual(r["logical_accesses"]["stride"]["total"], 4308031)
        self.assertEqual(r["observed_replay"]["mask-eager"]["weight_chunks"], 0)
        self.assertLessEqual(r["logical_accesses"]["mask-eager"]["total"], 4307688)

    def test_invalid_registration_counter_or_worker_usage(self):
        for mutate in ("registration", "worker", "weight", "memory", "order"):
            ledger = copy.deepcopy(self.ledger)
            row = next(r for r in ledger["runs"] if r["arm"] == "mask-eager")
            if mutate == "registration":
                ledger["plan_sha256"] = "0"*64
            elif mutate == "worker":
                ledger["processes"]["mask-eager"]["workers"] = 2
            elif mutate == "weight":
                row["replay"]["weight_chunks"] = 1
            elif mutate == "memory":
                row["memory"]["reserved_bytes"] = 1
            else:
                row["ordered_raw"] = "0"*64
            with self.assertRaises(ValueError):
                mask_wdreport.verify(ledger)

    def test_failure_cannot_contribute_to_a_complete_summary(self):
        ledger = copy.deepcopy(self.ledger)
        ledger["runs"][-1]["status"] = "timeout"
        r = mask_wdreport.verify(ledger)
        self.assertEqual(r["verified"], 54)
        self.assertEqual(r["failures"][0]["status"], "timeout")
        self.assertNotIn("logical_accesses", r)
