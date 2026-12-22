"""Check live-slot ownership, ties, interval resets and witnessed costs."""
from collections import defaultdict
from itertools import groupby
from operator import itemgetter
from pathlib import Path
import random
import tempfile
import unittest

import owner_check as model
import sweep_panel


def simulate(raw,width,middle):
    """Direct event simulation by sorted endpoints, using arbitrary-size sets."""
    live=defaultdict(lambda:defaultdict(set))
    advances=0
    for x,group in groupby(raw,itemgetter(0)):
        endpoints=list(group)
        def advance(event):
            _,i,_,after=event
            if after is not None and x//width==after//width:
                live[after][i//64].add(i)
        pending=set()
        for event in endpoints:
            i=event[1]
            if not pending and x in live:
                pending=live[x].pop(min(live[x]))
                if not live[x]:
                    del live[x]
                    advances+=int(bool(live))
            pending.discard(i)
            if middle:
                advance(event)
        if not middle:
            for event in endpoints:
                advance(event)
        if pending or x in live:
            raise AssertionError("unconsumed group")
    if live:
        raise AssertionError("unconsumed rows")
    return advances


class Owners(unittest.TestCase):
    def test_interval_bound_by_independent_dynamic_sets(self):
        rng=random.Random(5901)
        for k in (3,64,65,202):
            for _ in range(6):
                raw=[]
                for i in range(k):
                    ranks=sorted(rng.sample(range(18),rng.randint(2,10)))
                    for j,x in enumerate(ranks):
                        raw.append((x,i,ranks[j-1] if j else None,ranks[j+1] if j+1<len(ranks) else None))
                raw.sort()
                for w in (2,4,16,64):
                    f,c,j,r,d,e=model.occupation(raw,w)
                    self.assertTrue(d+e<=r<=j<=c<=f<=len(raw))
                    self.assertEqual(simulate(raw,w,False),d)
                    self.assertEqual(simulate(raw,w,True),d+e)

    def test_advancing_before_the_last_group_changes_the_cost(self):
        raw=[(0,1,None,1),(0,129,None,1),(1,1,0,2),(1,129,0,None),(2,1,1,None)]
        self.assertEqual(model.occupation(raw,64),(3,3,2,2,0,1))

    def test_freshness_and_capacity_at_predicate_boundaries(self):
        events=(0,)*6
        for count in (1,64,65,4096,4097,7777,16385):
            for w in (64,1024,4096):
                d=model.predicted(count,events,w,False,False)
                a=model.predicted(count,events,w,True,False)
                if "bytes" in d and "bytes" in a:
                    self.assertEqual(d["bytes"]-a["bytes"],7*w*((count+63)//64)-8*count)
        self.assertIn("bytes",model.predicted(1920,events,4096,False,True))
        self.assertEqual(model.predicted(1921,events,4096,False,True),dict(refused=True))

    def test_endpoint_extremes_and_empty_follower_relation(self):
        with tempfile.TemporaryDirectory() as tmp:
            path,meta=model.fixture("distant",None,Path(tmp),None)
            self.assertEqual(meta["rows"],65536)
            self.assertEqual(len(sweep_panel.packet(path,meta["rows"])),58)
            for side in (0,2):
                lanes,events=model.supports(path,side)
                self.assertEqual(lanes,127)
                self.assertEqual(model.occupation(events,4096),(0,)*6)
        self.assertEqual(list(model.generated("boundary")),sorted(set(model.generated("boundary"))))


if __name__=="__main__":
    unittest.main()
