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

    def test_registered_images_and_replayed_ownership(self):
        from collections import Counter
        import axis_panel
        import frontier_panel
        import owner_panel
        evidence=Path(__file__).resolve().parent/"evidence"
        specs=[
            ("anchors","anchors",16777216,"mixture ontology citations dense shared disjoint ragged overflow extreme skew many capacity distant boundary apart stair weave stacks"),
            ("bands","bands",16777216,"ontology citations shared disjoint ragged"),
            ("one","one",16777216,"citations dense shared ragged overflow"),
            ("wide","wide",16777216,"citations dense shared ragged overflow apart stair weave stacks"),
            ("zero","anchors",0,"citations shared ragged overflow many boundary"),
        ]
        counts=Counter()
        images={}
        for label,layout,cap,cases in specs:
            for name in cases.split():
                path=evidence/f"owner-{name}-{label}-v59.jsonl.gz"
                head,image,*_=axis_panel.records(path)
                self.assertEqual((head["revision"],head["binary"],head["case"],head["layout"],
                                  head["budget"]),("8a3422206bacb53580e461edc2cc61e3c17846cb","affd0969a2a4f6216561dcaff9fbf7683bfd10fc83c5873c09d4ba3f75236833",name,layout,cap))
                key=(name,layout)
                self.assertEqual(images.setdefault(key,image["sha256"]),image["sha256"])
                counts["cases"]+=1
                rows={(r["index"],r["plan"]):r for r in owner_panel.replay(path)}
                self.assertEqual(len(rows),290)
                counts["queries"]+=len(rows)
                if (label=="wide" or label in ("anchors","bands","one") and name in sweep_panel.CASES
                    or label=="zero" and name in ("citations","shared","ragged","overflow")):
                    old=evidence/f"frontier-{name}-{label}-v57.jsonl.gz"
                    previous,control,*_=axis_panel.records(old)
                    self.assertEqual(previous["data"],head["data"])
                    self.assertEqual(previous["trace_sha256"],head["trace_sha256"])
                    self.assertEqual(control["sha256"],image["sha256"])
                    counts["prior"]+=1
                    for prior in frontier_panel.replay(old):
                        if prior["plan"]=="Combined":
                            actual=rows[prior["index"],prior["plan"]]
                            for field,value in prior.items():
                                if field not in ("times","controls"):
                                    self.assertEqual(actual[field],value)
                            self.assertEqual(actual["controls"],prior["controls"]+
                                             (32*actual["predicates"] if actual["heads"] else 0))
                            counts["checks"]+=1
                for (i,plan),item in rows.items():
                    if plan!="Owner1024" or item["kind"]!="full" or not item["heads"]:
                        continue
                    old=rows[i,"Combined"]
                    direct=rows[i,"Direct1024"]
                    wide=rows[i,"Owner4096"]
                    small=rows[i,"Owner64"]
                    def cost(event):
                        return event["read_bytes"]+event["band_writes"]+event["win_writes"]
                    self.assertLessEqual(item["heap"],old["heap"])
                    if not item["win_refused"]:
                        self.assertLessEqual(item["heap"],small["heap"])
                        self.assertEqual(item["win_fixed"],208)
                    if not wide["win_refused"]:
                        self.assertLessEqual(wide["heap"],item["heap"])
                    counts["merges"]+=1
                    counts["saves"]+=int(item["heap"]<old["heap"])
                    counts["half"]+=int(item["heap"]*2<=old["heap"])
                    counts["traffic"]+=int(cost(item)<cost(direct))
                    counts["space"]+=int(item["win_bytes"]<direct["win_bytes"])
                    counts["small"]+=int(small["heap"]<old["heap"])
                    counts["wide"]+=int(wide["heap"]<old["heap"])
                    counts["direct_refused"]+=int(direct["win_refused"])
                    counts["owner_refused"]+=int(item["win_refused"])
                    counts["wide_refused"]+=int(wide["win_refused"])
        self.assertEqual(counts,dict(cases=43,queries=12470,prior=32,checks=1856,
                                     merges=124,saves=116,half=65,traffic=40,space=120,
                                     small=116,wide=112,direct_refused=4,
                                     owner_refused=0,wide_refused=4))


if __name__=="__main__":
    unittest.main()
