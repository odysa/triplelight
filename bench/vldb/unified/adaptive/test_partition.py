"""Exhaustive independence checks on the Boolean star oracle."""
from collections import Counter
from itertools import product
from pathlib import Path
import tempfile
import unittest

import certify_check
import partition_check as model
import partition_panel as panel
import reach_oracle


class TestPartition(unittest.TestCase):
    def test_support_collapse_and_all_star_subsets(self):
        for masks in product(range(16),repeat=3):
            freq=Counter(x for x in masks if x)
            classes=tuple(sorted(freq))
            columns={tuple(x for x in classes if x>>j&1) for j in range(4)}-{()}
            choices=[]
            for bits in range(1<<len(classes)):
                rows={x for i,x in enumerate(classes) if bits>>i&1}
                remaining={s for s in columns if any(x not in rows for x in s)}
                deposits=sum(n*(1 if x in rows else sum(x in s for s in remaining)) for x,n in freq.items())
                choices.append((len(rows)+len(remaining),deposits,rows,remaining))
            optimum=min(x[0] for x in choices)
            tight=[item for item in choices if item[0]==optimum]
            n,rows,forced,_=model.stars(classes)
            self.assertEqual(n,len(columns))
            self.assertEqual(rows,set().union(*(x[2] for x in tight)))
            self.assertEqual(forced,set.intersection(*(x[3] for x in tight)))
            common=Counter()
            bills={m:Counter() for m in model.POLICIES}
            model.price(freq,17,common,bills)
            self.assertEqual((bills["cover"]["tests"],bills["cover"]["deposits"]),
                             (17*optimum,min(x[1] for x in tight)))

    def test_unchanged_sampler_needs_a_strictly_mixed_product(self):
        with tempfile.TemporaryDirectory() as d:
            path,data=panel.Trial.fixture("hybrid",None,Path(d))
            trial=reach_oracle.oracle(path,"hybrid")
            self.assertEqual(data["rows"],1024)
            rounds,_,_=certify_check.schedule(trial)
            requests=rounds[1][1][0]
            self.assertEqual([requests[100+i] for i in range(5)],[1,2,3,20,24])
            c,rows,forced,_=model.stars((1,2,3,20,24))
            self.assertEqual((c,rows,forced),(5,{20,24},{(1,3),(2,3)}))

    def test_high_lanes_and_large_equivalence_classes(self):
        huge=(1<<64)-1
        self.assertEqual(model.stars((huge,))[:3],(1,{huge},set()))
        self.assertEqual(model.stars(tuple(1<<i for i in range(64)))[0],64)
        self.assertEqual(model.stars((1,1<<63,huge))[0],3)


    def test_replay_all_images_and_unchanged_controls(self):
        import axis_panel
        import transmit_panel
        evidence=Path(__file__).resolve().parent/"evidence"
        schedule={16:["trace"],128:["real"],255:["punctured"],
                  256:["matrix","degrees","real","carrier","hybrid"]}
        totals=Counter()
        shapes=[0]*6
        for k,names in schedule.items():
            for name in names:
                path=evidence/f"partition-{name}-{k}-v54.jsonl.gz"
                rows=axis_panel.records(path)
                head=next(rows)
                self.assertEqual((head["revision"],head["binary"],head["cap"]),
                    ("944183a9065f331a258629d6bf9af8ace20aba24",
                     "48dc88386a371cd4f7d6f0e9f51cb327e6bf89dd3550de448c2c0476beb7e064",k))
                paired=name!="hybrid"
                if paired:
                    prior=evidence/f"transmit-{name}-{k}-v53.jsonl.gz"
                    controls={(r["case"],r["arm"]):r for r in axis_panel.records(prior)
                              if r.get("task")=="build"}
                    old={(r["case"],r["layout"],r["method"],r["reader"]):r
                         for r in transmit_panel.replay(prior)}
                for entry in rows:
                    if entry.get("task")=="build":
                        totals["images"]+=1
                        if paired:
                            ref=controls[entry["case"],entry["arm"]]
                            for key in ("image_sha256","trace_sha256"):
                                self.assertEqual(entry[key],ref[key])
                            totals["paired"]+=1
                results={(r["case"],r["layout"],r["method"],r["reader"]):r for r in panel.replay(path)}
                totals["packets"]+=len(results)
                self.assertEqual(len(results),20*len(head["data"]))
                for key,item in results.items():
                    case,layout,mode,reader=key
                    if paired and reader in ("inverse","funded"):
                        for field,value in old[key].items():
                            if field not in ("times","peak"):
                                self.assertEqual(item[field],value)
                        totals["controls"]+=1
                    if reader!="cover":
                        continue
                    for i,value in enumerate(item["factor_rows"]):
                        shapes[i]+=value
                    totals["strict"]+=item["factor_strict"]
                    if not paired:
                        self.assertEqual(item["factor_strict"],1)
                    base=results[case,layout,mode,"funded"]
                    cost=item["local_read_bytes"]+item["factor_writes"]+item["table_writes"]
                    reference=base["local_read_bytes"]+base["table_writes"]
                    self.assertEqual(item["decoded"],base["selected_events"])
                    totals["higher"]+=int(cost>reference)
                    if name=="real":
                        self.assertGreater(cost,reference)
                        totals["avoided"]+=base["decoded"]-item["decoded"]
        self.assertTrue(all(shapes))
        self.assertEqual(totals,dict(images=36,paired=34,packets=360,controls=136,strict=128,
                                     higher=55,avoided=6144292))


if __name__=="__main__":
    unittest.main()
