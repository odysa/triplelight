"""Independent A82 structural and paired comparisons."""

import unittest

from compose_code import choose, coded, projection, ternary_price, vector
from compose_check import OUT, audit, inventory
from terminal_check import geometry


class Compose(unittest.TestCase):
    def test_price_for_every_legal_depth_and_residue_including_partial_buckets(self):
        for o in (129,137,141,163,257,311,513,907):
            c,r=geometry(o)
            rows=[(i,0,x) for i in range(3) for x in range(o)
                  if i==0 or (x*13+i)%11<=5]
            starts,labels,meta=inventory(rows)
            best=None
            for t in range(c-r+1):
                shape=dict(period=c,pairs=r,first=t)
                transformed=list(coded(labels,shape))
                digits=[q for q,_ in transformed]
                pairs=sum(p for _,p in transformed)
                high=projection(starts,digits,o)
                for k,profile in meta["coarse"].items():
                    self.assertEqual(high[k][:len(profile)],profile)
                prices,_=ternary_price(high["active"],high["rights"])
                for d in range(1,len(meta["coarse"]["active"])):
                    total=prices[d]-vector(len(rows))+vector(pairs)+8
                    candidate=total,d,pairs,t
                    best=candidate if best is None else min(best,candidate)
            forced=choose(meta,"project")
            self.assertEqual(best,tuple(forced[key] for key in ("cost","depth","active","first")))

    def test_citations_corrects_a_storage_loss_without_changing_the_prior_image(self):
        images,_,_=audit("citations",OUT)
        self.assertEqual(images["price"]["image"],images["off"]["image"])
        self.assertEqual(images["project"]["image"],images["compose"]["image"])
        self.assertLess(images["compose"]["length"],images["price"]["length"])

    def test_projected_intervals_require_all_six_residue_bits_to_survive(self):
        for o in (2,3,99,127,128,255,256):
            meta=inventory([(i,0,i) for i in range(o)])[2]
            self.assertIsNone(choose(meta,"project"))
            self.assertEqual(choose(meta,"price"),choose(meta,"compose"))


if __name__=="__main__":
    unittest.main()
