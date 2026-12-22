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

    def test_prior_images_mask_schedule_and_tie_pressure(self):
        import axis_panel
        import chains_panel
        import owner_panel
        evidence=Path(__file__).resolve().parent/"evidence"
        specs=[
            ("anchors","anchors",16777216,"mixture ontology citations dense shared disjoint ragged overflow extreme skew many capacity distant boundary apart stair weave stacks unordered reverse crossing"),
            ("bands","bands",16777216,"ontology citations shared disjoint ragged"),
            ("one","one",16777216,"citations dense shared ragged overflow"),
            ("wide","wide",16777216,"citations dense shared ragged overflow apart stair weave stacks"),
            ("zero","anchors",0,"citations shared ragged overflow many boundary"),
        ]
        counts=Counter()
        images={}
        for label,layout,cap,cases in specs:
            for name in cases.split():
                path=evidence/f"chains-{name}-{label}-v60.jsonl.gz"
                head,image,*_=axis_panel.records(path)
                self.assertEqual((head["revision"],head["binary"],head["case"],head["layout"],
                                  head["budget"]),("98d8a8b930f1004c8874a3db8f351c9c18bd1f32","2bf419eff1a91fc144fe003f6a208e5711672a36808397cd4ffe16d481d67985",name,layout,cap))
                key=(name,layout)
                self.assertEqual(images.setdefault(key,image["sha256"]),image["sha256"])
                counts["cases"]+=1
                rows={(r["index"],r["plan"]):r for r in chains_panel.replay(path)}
                self.assertEqual(len(rows),348)
                counts["queries"]+=len(rows)
                if name in model.owners.CASES:
                    old=evidence/f"owner-{name}-{label}-v59.jsonl.gz"
                    previous,control,*_=axis_panel.records(old)
                    self.assertEqual(previous["data"],head["data"])
                    self.assertEqual(previous["trace_sha256"],head["trace_sha256"])
                    self.assertEqual(control["sha256"],image["sha256"])
                    counts["prior"]+=1
                    for prior in owner_panel.replay(old):
                        if prior["plan"] in ("Combined","Owner1024"):
                            actual=rows[prior["index"],prior["plan"]]
                            self.assertTrue(all(actual[k]==v for k,v in prior.items() if k!="times"))
                            counts["checks"]+=1
                for (i,plan),item in rows.items():
                    if plan!="Cached1024" or item["kind"]!="full" or not item["heads"]:
                        continue
                    old=rows[i,"Combined"]
                    owner=rows[i,"Owner1024"]
                    wide=rows[i,"Cached4096"]
                    natural=rows[i,"Chain1024"]
                    forced=rows[i,"Replay1024"]
                    def cost(event):
                        return event["read_bytes"]+event["band_writes"]+event["win_writes"]
                    self.assertEqual(item["heap"],owner["heap"])
                    self.assertLessEqual(wide["heap"],item["heap"])
                    self.assertEqual(item["win_fixed"],256)
                    self.assertLessEqual(wide["win_bytes"],66560)
                    if name=="skew":
                        self.assertEqual(item["win_followers"],item["win_cached"])
                        self.assertEqual(item["win_reads"],0)
                    counts["merges"]+=1
                    counts["saves"]+=int(item["heap"]<old["heap"])
                    counts["space"]+=int(item["win_bytes"]<owner["win_bytes"])
                    counts["less"]+=int(cost(item)<cost(owner))
                    counts["more"]+=int(cost(item)>cost(owner))
                    counts["sort"]+=int(item["win_replayed"]>0)
                    counts["cached"]+=int(item["win_cached"]>0)
                    counts["entire"]+=int(item["win_cached"]==item["win_followers"]>0)
                    counts["control"]+=int(cost(item)<cost(natural))
                    counts["order"]+=int(cost(natural)<cost(forced))
                    counts["wide"]+=int(wide["heap"]<item["heap"])
                    counts["broad"]+=int(cost(wide)<cost(item))
        self.assertEqual(counts,dict(cases=46,queries=16008,prior=43,checks=4988,
                                     merges=136,saves=126,space=136,less=103,more=33,
                                     sort=53,cached=126,entire=92,control=126,
                                     order=108,wide=56,broad=0))


if __name__=="__main__":
    unittest.main()
