"""Receipt mutation tests. Generated rotations and every hidden location."""
import unittest

from . import mask_locations, mask_report
from .mask_capture import DIRECTORY
from .linked_dispatch import lines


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
