"""Cross-check the interval rule against a direct pending-row simulation."""
from collections import Counter,defaultdict
from operator import itemgetter
from pathlib import Path
import random
import tempfile
import unittest

import chains_check as model


def simulate(steps,width):
    starts=defaultdict(list)
    labels=set()
    for u,p,_,v in steps:
        if u//width==v//width:
            starts[u].append((v,p))
            labels.update((u,v))
    waiting=defaultdict(list)
    cached=None
    counts=Counter()
    for x in sorted(labels):
        if x in waiting:
            order=waiting.pop(x)
            counts["rows"]+=1
            if cached==x:
                cached=None
                counts["cached_rows"]+=1
                counts["cached"]+=len(order)
            elif any(y!=cached for y in waiting):
                counts["advances"]+=1
            line=[]
            for p in order:
                if not line or p<line[0]:
                    line.insert(0,p)
                else:
                    line.append(p)
            if line!=sorted(line):
                counts["rebuilt"]+=1
                counts["replayed"]+=len(order)
                counts["cells"]+=len({p//64 for p in order})
                counts["clusters"]+=len({p//4096 for p in order})
        for y,p in starts[x]:
            if not waiting:
                cached=y
            waiting[y].append(p)
            counts["followers"]+=1
    if waiting or cached is not None:
        raise AssertionError("nonempty state")
    return counts


class Chains(unittest.TestCase):
    def test_interval_model_over_arbitrary_lane_orders(self):
        rng=random.Random(6001)
        for k in (3,17,129):
            for _ in range(8):
                steps=[]
                for lane in range(k):
                    values=sorted(rng.sample(range(31),rng.randint(2,15)))
                    for u,v in zip(values,values[1:]):
                        steps.append((u,lane,rng.randrange(7),v))
                for key in (None,itemgetter(0,2,1)):
                    steps.sort(key=key)
                    for width in (4,8,32):
                        result=model.predict(k,steps,width,True,False)
                        direct=simulate(steps,width)
                        for field in ("followers","rows","cells","clusters","advances",
                                      "cached","cached_rows","rebuilt","replayed"):
                            self.assertEqual(direct[field],result[field])

    def test_ascending_descending_and_interior_arrivals(self):
        self.assertFalse(model.disorder([4,3,5,6,2,1,7]))
        self.assertFalse(model.disorder([4,3,2,1]))
        self.assertTrue(model.disorder([4,3,1,5,2]))

    def test_a_held_row_is_already_detached(self):
        chain=[(i,0,1,i+1) for i in range(20)]
        stats=model.predict(1,chain,64,True,False)
        self.assertEqual(stats["cached_rows"],20)
        self.assertEqual(stats["reads"],0)
        self.assertEqual(stats["writes"],stats["bytes"]+4)

    def test_only_the_predicate_last_order_needs_a_rebuild(self):
        with tempfile.TemporaryDirectory() as tmp:
            path,meta=model.fixture("unordered",None,Path(tmp),None)
            self.assertEqual(meta["rows"],512*257)
            raw=model.next_support(path,0)
            middle=model.predict(257,sorted(raw),1024,True,False)
            last=model.predict(257,sorted(raw,key=itemgetter(0,2,1)),1024,True,False)
            self.assertEqual(middle["replayed"],0)
            self.assertEqual(last["replayed"],511*257)
            self.assertEqual(last["cached"],511*257)


if __name__=="__main__":
    unittest.main()
