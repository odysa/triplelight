"""Check construction, high-gap fallback, frontier grants and refusal boundaries."""

import copy
import json
import unittest

from packed_check import ARCHIVE, accesses, audit, prior, PACKED, a96, verify
from packed_cost import MAX, admissible, bound, directory, exact, grant, posting


class Packed(unittest.TestCase):
    def test_low_assignment_count_and_alignment(self):
        for g in (1,2,3,7,63,64,65,97,128,129,317):
            for k in range(32):
                gap = min(MAX-g,(g<<k)+(1<<k)-1)
                low,words,anchors,stores = posting(g+gap,g)
                high = gap >> low
                expected = ((g*low+63)//64 + (g+high+63)//64*int(high>0))
                self.assertEqual(words,expected)
                marks = sum(i%64==0 for i in range(g)) if high else 0
                writes = sum(1+int(i*low%64+low>64) for i in range(g)) if low else 0
                self.assertEqual((anchors,stores),(marks,writes+marks+g*int(high>0)))

    def test_worst_live_bytes_over_every_small_degree_sequence(self):
        for s in range(1,33):
            for p in range(1,10):
                scores = {0:0}
                for _ in range(p):
                    stage = {}
                    for g in range(1,s+1):
                        _,words,samples,_ = posting(s,g)
                        for n,b in scores.items():
                            stage[n+g] = max(stage.get(n+g,0),b+8*words+4*samples)
                    scores = stage
                for m,maximum in scores.items():
                    if m>=s:
                        self.assertLessEqual(directory(m,p)+maximum,bound(m,s,p))
        sparse = exact(65536,[1]*65536)
        self.assertGreater(sparse["live"],4*65536)

    def test_admission_for_a_fixed_worst_case_object_domain(self):
        n,s,p = 1253567798,92498623,8604
        budget = 1792<<20
        m = admissible(n,s,p,n,budget)
        self.assertEqual(m,534057572)
        self.assertEqual(grant(n,m,s,p,n)[0],budget-4)
        self.assertEqual(grant(n,m+1,s,p,n)[0],budget+4)
        self.assertEqual(grant(n,n,s,p,n)[0],3128445268)
        self.assertIsNone(admissible(n,s,p,n,1))
        self.assertEqual(admissible(n,s,p,n,4096<<20),n)

    def test_very_long_gap_defers_only_part_of_one_sample_interval(self):
        rows = [(s,p,s%89) for s in range(131072) for p in (0,1)
                if not p or s<=4096 or s>=126977]
        report = accesses(rows)
        self.assertEqual(report["groups"],[131072,8192])
        self.assertEqual(report["stops"][str(len(rows))][-1],63)

    def test_source_and_owner_fields_are_checked_independently(self):
        head,queries,visits = audit("ontology")
        query = queries[0]
        n = query["edges"]
        row = visits["packed"]["stream",0,n][a96.CAP]
        self.assertEqual(row["packed"][6],167)
        head = head | dict(env=prior.OPTIONS | PACKED)
        census = json.loads((ARCHIVE/"ontology.json").read_text())
        census["exact"] = exact(head["subjects"],census["groups"])
        verify(row,head,query,n,a96.CAP,census)
        for field,count in (("receipt",12),("packed",9),("source",4)):
            for i in range(count):
                bad = copy.deepcopy(row)
                bad[field][i] = 1<<60
                with self.subTest(field=field,index=i),self.assertRaises(ValueError):
                    verify(bad,head,query,n,a96.CAP,census)


if __name__ == "__main__":
    unittest.main()
