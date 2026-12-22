"""Adversarial first-output regression and independent trace checks."""
import unittest

from initial_check import OUT, audit, check_modes, credits
from ordinal_check import audit_factors


class Initial(unittest.TestCase):
    key = "pso", None, 1, "seeded", "refund"

    def test_relay_does_not_mint_initial_credits(self):
        plain, tables, _ = audit("hot-last",OUT,None)
        self.assertEqual(plain[self.key]["read_bytes"],328)
        for mode,expected in (("off",(0,0,0,496)), ("interior",(9,9,9,352)),
                              ("relay",(0,0,0,496)), ("both",(9,11,11,320))):
            row = tables[mode][self.key]
            self.assertEqual(tuple(row[k] for k in
                ("initial_words","probe_words","probe_hits","read_bytes")),expected)
        row["initial_words"] += 1
        with self.assertRaises(ValueError):
            audit_factors(tables["both"],10)

    def test_one_miss_is_tight(self):
        _, tables, _ = audit("lagged",OUT,None)
        row = tables["both"][self.key]
        self.assertEqual((row["probe_words"],row["probe_hits"]),(1,0))
        self.assertEqual(row["read_bytes"]-tables["off"][self.key]["read_bytes"],8)
        row["probe_words"] += 1
        with self.assertRaises(ValueError):
            check_modes(tables,dict(depth=1))

    def test_selector_changes_cannot_hide_unrelated_reads(self):
        _, tables, _ = audit("suffix",OUT,None)
        tables["both"][self.key]["read_bytes"] += 8
        with self.assertRaises(ValueError):
            check_modes(tables,dict(depth=1))

    def test_omitted_ranks_via_explicit_residues(self):
        for lanes in (1,2,3):
            spec = dict(half=4,pivot=0,lanes=lanes,depth=3)
            hist = [11]*(4+5*lanes)
            self.assertEqual(credits(hist,spec,"off"),1)
            self.assertEqual(credits(hist,spec,"both"),4-(lanes==1))
            spec["pivot"]=1
            self.assertEqual(credits(hist,spec,"both"),1)


if __name__ == "__main__":
    unittest.main()
