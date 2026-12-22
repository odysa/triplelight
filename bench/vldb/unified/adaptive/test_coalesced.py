"""Independent enumeration including noncanonical physical lists."""
from itertools import permutations, product
import unittest

import coalesced_check as exact
import prefix_check


def profile(groups,orders):
    physical=[]
    start=0
    for row,sequence in zip(groups,orders,strict=True):
        physical.append([(start+i,start+i,row[i]) for i in sequence])
        start+=len(row)
    return prefix_check.metrics(physical)


class WholeWords(unittest.TestCase):
    def test_all_permutations_and_forms(self):
        subsets=[tuple(x for x in range(3) if mask>>x&1) for mask in range(1,8)]
        checked=0
        for groups in product(subsets,repeat=3):
            n=sum(map(len,groups))
            options=[tuple(permutations(range(len(g)))) for g in groups]
            all_scores=[profile(groups,orders) for orders in product(*options)]
            for width,prices,fee in (
                    (1,(1,1,1,5),1),(13,(3,7,2,8),1),(33,(1,0,0,0),2),
                    (48,(0,0,0,0),1),(63,(1,1,1,4),0),(64,(65535,)*4,65535)):
                def score(values,linked):
                    size=exact.words(values[3],width)+(n+6)//8 if linked else exact.words(n,width)
                    return prefix_check.objective(prices,values)+fee*size,values[0],linked
                optimum=min(score(values,b) for values in all_scores for b in (True,False))
                best,orders,linked,states=exact.solve(groups,prices,width,fee,"Joint")
                self.assertEqual(optimum,score(profile(groups,orders),linked))
                self.assertEqual(optimum,(*best,linked))
                self.assertLessEqual(states,64)
                checked+=1
        self.assertEqual(checked,2058)

    def test_rounding_excludes_every_linear_price(self):
        import route_check
        groups=route_check.PATTERNS["rounded"]
        prices=1,0,0,0
        frontier=exact.all_counts(groups,prices)
        self.assertEqual({e:h for (e,_),(_,h,_) in frontier.items()},{0:1,1:4,2:5})
        for mode,cost,h,linked in [("AfterPlacement",57,1,False),("Joint",56,4,True),
                                     ("Unpacked",60,4,False)]:
            best,orders,form,_=exact.solve(groups,prices,13,1,mode)
            self.assertEqual((best,form),((cost,h),linked))
            self.assertEqual(profile(groups,orders)[0],h)

    def test_all_residues_and_word_budgets(self):
        for w in range(1,65):
            groups=[(1,),(0,1)]*85+[(1,)]
            q=exact.preflight(groups,w)
            self.assertLessEqual(q,64)
            if w>=3:
                self.assertEqual(q,64//exact.gcd(w,64))
            self.assertEqual(exact.preflight([(i,) for i in range(256)],w),0)

    def test_mask_padding_and_both_marker_bits(self):
        import occurrence_check
        import struct
        ids=[0,0,7,7,7,1,1,2,0,0,0]
        raw=occurrence_check.column(ids,expanded=True,linked=True)
        self.assertEqual(struct.unpack_from("<QIB",raw),(0,0xc000000b,131))
        self.assertEqual(raw[13:15],bytes((0x2d,3)))
        self.assertEqual(int.from_bytes(raw[15:],"little"),7*8+64+2*512)
