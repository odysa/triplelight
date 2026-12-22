"""Preserve each traversal price and reject altered sample or replay work."""

import copy
import unittest

from census_check import CAP, audit, compare
from packed_cost import admissible, grant


class Census(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ontology = audit("ontology")

    def test_shared_census_verifies_the_extra_bin_write_and_fallback_bytes(self):
        head,queries,controls,visits = self.ontology
        for stop in queries[0]["stops"]:
            key = "stream",0,stop
            before,after = (item["joint"][key][CAP] for item in (controls,visits))
            self.assertLess(after["reads"],before["reads"])
            self.assertGreater(after["buffered"],before["buffered"])
            for field in ("reads","buffered","decoded","sorted"):
                bad = after | {field:after[field]+1}
                with self.subTest(field=field),self.assertRaises(ValueError):
                    compare(before,bad,head["predicates"])
            for i in range(9):
                bad = copy.deepcopy(after)
                bad["packed"][i] += 1
                with self.subTest(field=i),self.assertRaises(ValueError):
                    compare(before,bad,head["predicates"])

    def test_deeper_census_cost_is_rejected_even_if_priced_consistently(self):
        head,_,controls,visits = self.ontology
        before,after = (item["leaves" if i else "packed"]["flat",0,1][CAP]
                        for i,item in enumerate((controls,visits)))
        diff = before["packed"][0]-after["packed"][0]+1
        bad = copy.deepcopy(after)
        bad["packed"][0] += diff
        bad["reads"] += diff
        with self.assertRaises(ValueError):
            compare(before,bad,head["predicates"])

    def test_tighter_object_bound_is_explicit(self):
        n,s,p,o = 1253567798,92498623,8604,305877616
        budget = 1792<<20
        m = admissible(n,s,p,o,budget)
        self.assertEqual(m,539039880)
        self.assertEqual(grant(n,m,s,p,o)[0],budget)
        self.assertGreater(grant(n,m+1,s,p,o)[0],budget)
        self.assertGreater(grant(n,m,s,p,n)[0],budget)


if __name__ == "__main__":
    unittest.main()
