"""Independent feasibility checks for sign pricing and early stopping."""
from fractions import Fraction
import itertools
import unittest

from .chunk_model import estimate, family, witness
from .chunk_report import CASES, POLICIES, prediction, structure


class WeighingProof(unittest.TestCase):
    def test_all_hidden_allocations_with_two_unweighed_signs(self):
        for negative, positive in itertools.product(range(1, 5), repeat=2):
            labels = (negative, positive)
            for before, after in itertools.product(range(4), repeat=2):
                lo = (negative+before, positive+after)
                for spare in range(10):
                    n = sum(lo)+spare
                    possible = {
                        positive + 3*(lo[1]+yes) > negative + 3*(lo[0]+spare-yes)
                        for yes in range(spare+1)
                    }
                    expected = possible.pop() if len(possible) == 1 else None
                    self.assertIs(witness(labels, n, lo, (1, 1)), expected)

    def test_the_terminal_head_weight_survives_a_complete_chunk(self):
        for sign in (-1, 1):
            a = [1, -1]*15 + [1, 1000*sign]
            plan, counters = estimate(a, "certified")
            self.assertEqual(counters["weight_reads"], 0)
            self.assertEqual(counters["weight_chunks"], 0)
            self.assertEqual(counters["index_words"], 1)
            self.assertEqual(plan.complement, sign > 0)

    def test_the_fixed_model_exposes_both_tight_bounds(self):
        for m in (1, 2, 7, 33, 64):
            for certified, policy in enumerate(("priced", "certified")):
                weights = family(m, certified)
                plan, counts = estimate(weights, policy)
                self.assertEqual((counts["weight_reads"], counts["weight_chunks"]), (31*m, 2*m))
                self.assertEqual((plan.marks, plan.complement), (31*m, False))
                self.assertEqual(counts["total"]-counts["oracle"], 39*m)
                if certified:
                    self.assertLess(Fraction(counts["total"], counts["oracle"]), Fraction(1387, 1153))
                else:
                    self.assertEqual(Fraction(counts["total"], counts["oracle"]), Fraction(77, 64))

    def test_a_price_can_select_more_occurrences_and_fewer_labels(self):
        a = CASES["head-trade"]
        minority, source = estimate(a, "anchored")
        priced, result = estimate(a, "priced")
        self.assertEqual((minority.marks, priced.marks), (2047, 2048))
        self.assertEqual((source["marked_labels"], result["marked_labels"]), (2047, 1))
        self.assertEqual(source["total"]-result["total"], 2043)

    def test_the_two_direct_scans_reconstruct_the_same_comparator(self):
        plans = {(key, arm): prediction(weights, arm) for key, weights in CASES.items() for arm in POLICIES}
        checked = structure(plans)
        self.assertEqual(checked["full-bound"]["arms"]["priced"]["ratio"], "77/64")
        for row in checked.values():
            arms = row["arms"]
            self.assertEqual(arms["retain"], arms["certified"])
            self.assertEqual(arms["stride"], arms["bitmap"])
            self.assertLessEqual(arms["certified"]["total"], arms["priced"]["total"])
