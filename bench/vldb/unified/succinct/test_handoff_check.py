"""Census, owner charge, negative controls and before/after accounting."""

import copy
import unittest

from handoff_check import audit, verify, prior, POLICIES


class Handoff(unittest.TestCase):
    def test_arena_rounds_a_complete_pair_of_slices(self):
        for n in range(1,129):
            m = (2*n+2)//3
            for cap in (0,1,3,n//2,n):
                for fixed in (False,True):
                    args = (n,m,257,4,n)
                    need,stage,live,total = prior.charge(*args,cap,fixed,True)
                    base = prior.charge(*args,0,fixed)[3]
                    free = max(0,n+n//2 - (live+base)//4)
                    k = max(i for i in range(cap+1) if i+i//2 <= free)
                    self.assertEqual(total,base+4*(k+k//2))
                    self.assertEqual(need,(64 << 10)+max(stage,live+total))

    def test_each_census_field_is_checked(self):
        head, queries, reports = audit("distributed")
        desc = queries[0]
        stop = desc["edges"]
        row = reports["joint"]["stream",0,stop][131072]
        head = head | dict(env=prior.OPTIONS | POLICIES["joint"])
        verify(row,head,desc,stop,131072)
        for index in range(4):
            bad = copy.deepcopy(row)
            bad["subtree"][index] = 1 << 62
            with self.subTest(field=index), self.assertRaises(ValueError):
                verify(bad,head,desc,stop,131072)

    def test_flat_and_clipped_controls_cannot_claim_a_tree_transition(self):
        _, _, records = audit("ontology")
        for policy in POLICIES:
            for (arm,_,_),batch in records[policy].items():
                if arm == "stream":
                    continue
                for row in batch.values():
                    self.assertEqual(row["subtree"],[0]*4)


if __name__ == "__main__":
    unittest.main()
