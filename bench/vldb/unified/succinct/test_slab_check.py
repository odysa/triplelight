"""Verify sparse slab costs through long gaps and adversarial alignment."""

import copy
import unittest

from packed_cost import exact
from slab_check import CAP, accesses, audit, compare, slab_exact, work


class Slab(unittest.TestCase):
    def test_two_sided_directory_never_exceeds_ordinary_anchor_count(self):
        for g in (*range(1,8193),65536,65537,1<<23):
            for s in (g,2*g-1,3*g-2,5*g-2):
                # Other predicates make the joint domain feasible.
                groups = [g,s]
                old = exact(s,groups)
                new = slab_exact(s,groups)
                saved = old["anchors"]-new["anchors"]
                self.assertLessEqual(new["anchors"],old["anchors"])
                self.assertEqual(old["live"]-new["live"],4*saved)
                self.assertEqual(old["stores"]-new["stores"],saved)

    def test_prefix_counts_select_the_right_slab_with_many_equal_boundaries(self):
        positions = list(range(1159))+list(range(31000,34600))
        prices = list(work(positions,50733))
        self.assertTrue(all(0<=a<=27 and 1<=b<=4 for a,b in prices))
        self.assertEqual([v[1] for v in prices],[(x//64)%4+1 for x in positions])

    def test_last_anchor_before_a_large_gap_preserves_later_lookups(self):
        rows = [(s,p,s%89) for s in range(131072) for p in (0,1)
                if not p or s<=4096 or s>=126977]
        reads,high,low = accesses(rows)[str(len(rows))]
        self.assertTrue(0<reads<=27*8192)
        self.assertTrue(8192<=high<=4*8192)
        self.assertTrue(8192<=low<=2*8192)

    def test_real_omissions_have_no_inverse_and_all_cost_changes_are_checked(self):
        _,queries,reference,results = audit("ontology")
        key = "stream",0,queries[0]["edges"]
        old,new = (v["joint"][key][CAP] for v in (reference,results))
        self.assertEqual(old["packed"][6:8],[167,35584])
        self.assertEqual(new["packed"][6:8],[0,0])
        self.assertEqual(old["reads"]-new["reads"],35584)
        self.assertLess(new["receipt"][2],old["receipt"][2])
        for i in range(12):
            bad = copy.deepcopy(new)
            bad["receipt"][i] += 1
            with self.subTest(field=i),self.assertRaises(ValueError):
                compare(old,bad)


if __name__ == "__main__":
    unittest.main()
