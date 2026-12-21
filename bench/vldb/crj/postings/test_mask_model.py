"""Independent endpoint-count, hidden-location and per-input certificate checks."""
import json
import unittest
from fractions import Fraction

from . import mask_dispatch, mask_envelope, mask_game, mask_model
from .chunk_model import estimate as old
from .mask_capture import CASES


class MaskProof(unittest.TestCase):
    def test_eager_budget_is_maximal_given_only_the_number_of_unseen_labels(self):
        for d in range(100):
            h = d-d//32-(d+31)//32
            for n in (d, d*3, d*32, d*33, d*64, d*96):
                expected = 0
                for e in range(1, h+1):
                    worst = max(min(p, h-e-p) for p in range(h-e+1))
                    if 565*(e+worst+4*(d//32)) <= 114*(d+2*((n+31)//32)):
                        expected = e
                self.assertEqual(mask_model.eager_budget(d, n), expected)

    def test_charged_witness_and_minimax_probe_game(self):
        self.assertIsNone(mask_game.game(6, 4, 3))
        self.assertEqual(mask_game.game(6, 4, 4), (3, 0))
        self.assertEqual(mask_game.game(6, 4, 5), (3, 1))
        self.assertEqual(mask_game.game(6, 4, 6), (0, 6))
        row = mask_game.charged(32, False)
        self.assertEqual((row["cap"], row["critical_offset"], row["charged_regret"]), (492, 45, 493))

    def test_first_counts_can_change_the_selected_probe_class(self):
        a = CASES["free-count-loss"]
        self.assertEqual(old(a, "certified")[1]["weight_reads"], 1)
        self.assertEqual(mask_model.policy(a, "mask-certified")[1]["weight_reads"], 2)
        self.assertEqual(mask_model.policy(a, "mask-budget")[1]["weight_reads"], 1)
        self.assertEqual(mask_model.policy(a, "mask-interleave")[1]["weight_reads"], 1)

    def test_prefix_word_boundaries_and_price_tightness(self):
        for name in ("yes-first", "no-first"):
            plan, c = mask_model.policy(CASES[name], "mask-prefix")
            self.assertEqual((plan.labels, c["index_words"], c["weight_reads"]), (31, 0, 0))
            self.assertEqual(c["total"], c["oracle"])
        _, full = mask_model.policy(CASES["full-bound"], "mask-price")
        self.assertEqual(Fraction(full["total"], full["oracle"]), Fraction(113, 94))

    def test_large_ordinal_count_can_admit_only_a_partial_eager_pass(self):
        w = CASES["eager-resume"]
        self.assertEqual(mask_model.eager_budget(len(w), sum(map(abs, w))), 25)
        _, stats = mask_model.policy(w, "mask-eager")
        self.assertEqual((stats["weight_reads"], stats["weight_chunks"]), (240, 15))
        a = CASES["eager-loss"]
        baseline = mask_model.policy(a, "mask-prefix")[1]
        candidate = mask_model.policy(a, "mask-eager")[1]
        self.assertGreater(candidate["total"], baseline["total"])

    def test_earlier_replay_needs_no_unpublished_weights_for_the_envelope(self):
        envelope = mask_envelope.report()
        self.assertEqual(envelope["totals"]["costs_only_upper"], 4307973)
        self.assertEqual(envelope["totals"]["previous_probe_upper"], 4307688)
        self.assertEqual(len(envelope["cases"]), 10)
        for row in envelope["cases"].values():
            self.assertLessEqual(row["previous_probe_upper"], row["costs_only_upper"])
            self.assertLessEqual(row["costs_only_upper"], row["prior_bitmap"])
        direct = dict(pairs=64, rows=128, marked_labels=32, marked_rows=64, best=296)
        with self.assertRaisesRegex(ValueError, "second pass"):
            mask_envelope.bounds(dict(linked=direct, negative=direct))

    def test_registration_pins_the_study_before_any_worker_runs(self):
        self.assertEqual(json.loads(mask_dispatch.REGISTRATION.read_bytes()), mask_dispatch.plan())
        self.assertEqual(len(mask_dispatch.registered()), 64)
        plan = mask_dispatch.plan()
        self.assertEqual(len(plan["requests"]), 11)
        self.assertEqual(plan["policies"][-1], plan["held_out_control"])
