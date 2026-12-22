"""Run overlap, cache admission and placement controls."""
from collections import Counter
from itertools import permutations
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

import join_model
import transmit_check as model
import transmit_panel as panel


class TestTransfer(unittest.TestCase):
    def test_all_legal_interleavings_of_six_distinct_edges(self):
        # Every order with one contiguous list per owner. Each list may
        # itself have arbitrary permutations, beyond currently stored forms.
        edges=[(s,y) for s in range(2) for y in range(3)]
        seen=set()
        for order in permutations(edges):
            if len(model.stretches(order,0))>2:
                continue
            for linked in (False,True):
                part=SimpleNamespace(carrier=2,rows=order,n=6,ordinal=True,linked=linked,
                                     events=[y for _,y in order])
                part.literal_count=len(model.stretches(order,1)) if linked else part.n
                segment=model.Segment.of(part)
                seen.add(segment.minimum)
                for active in [(0,1),(2,1),(3,0),(1,5)]:
                    front=[{i:1 for i in range(3) if mask>>i&1} for mask in active]
                    bill=Counter()
                    segment.add(front,active,bill)
                    contacts=sum(x in front[0] for x,y in edges)+sum(y in front[1] for x,y in edges)
                    self.assertEqual(contacts,bill["contacts"])
                    self.assertLessEqual(bill["emitted"],contacts)
                    raw,grouped,_,funded=[model.costs(bill,arm,contacts) for arm in model.ARMS[1:]]
                    self.assertEqual(raw["probes"],12)
                    self.assertLessEqual(grouped["probes"],12)
                    self.assertLessEqual(funded["table_reads"]+funded["table_writes"],16*funded["hits"])
        self.assertEqual(seen,{5,6})

    def test_admission_with_wide_shifted_masks(self):
        limit=(1<<64)-1
        for mask in (0,limit):
            self.assertIsNone(model.offer(mask,2,128))
        for offset in range(64):
            for high in range(offset,64):
                mask=(2<<high)-(1<<offset)
                if mask==limit:
                    continue
                for classes in (2,7,31,160,256):
                    width,paid=model.offer(mask,classes,192)
                    self.assertLess(mask>>offset,256**width-1)
                    self.assertGreaterEqual(mask>>offset,256**(width-1)-1)
                    if paid:
                        for actual in (192,224,256):
                            for keys in (1,classes):
                                self.assertLessEqual(width*(actual+classes+keys)+16*keys,16*actual)
        self.assertIsNone(model.offer(1,257,256))

    def test_reversed_control_and_degree_skew(self):
        clouds={}
        for case in panel.CONTROLS:
            with tempfile.TemporaryDirectory() as folder:
                path,data=panel.Trial.fixture(case,None,Path(folder))
                edges=list(join_model.triples(path))
                self.assertEqual(len(edges),data["rows"])
                self.assertEqual(edges,sorted(set(edges)))
                clouds[case]=edges
        self.assertEqual(sorted((o,p,s) for s,p,o in clouds["aliases"]),clouds["flipped"])
        self.assertEqual(len({o for _,_,o in clouds["scarce"]}),225*32)

    def test_all_replays_against_prior_images_and_receipts(self):
        import axis_panel
        import certify_panel
        evidence=Path(__file__).resolve().parent/"evidence"
        schedule={16:["trace"],128:["real"],255:["punctured"],
                  256:["matrix","degrees","real","carrier"]}
        totals=Counter()
        for k,names in schedule.items():
            for name in names:
                path=evidence/f"transmit-{name}-{k}-v53.jsonl.gz"
                records=axis_panel.records(path)
                head=next(records)
                self.assertEqual((head["revision"],head["binary"]),
                    ("8e2b0c1cba74fedc59aa88e0b2b7b8cdedd86c7f",
                     "3c41c719aecbb204ac5b7ba8be65d76aab037370d86b342ba059c9c69f349354"))
                self.assertEqual(head["cap"],k)
                paired=name!="carrier"
                if paired:
                    previous=evidence/f"certify-{name}-{k}-v52.jsonl.gz"
                    builds={(r["case"],r["arm"]):r for r in axis_panel.records(previous)
                            if r.get("task")=="build"}
                    outcomes={(r["case"],r["arm"],r["method"]):r for r in certify_panel.replay(previous)}
                for record in records:
                    if record.get("task")=="build":
                        totals["archives"]+=1
                        if paired:
                            prior=builds[record["case"],record["arm"]]
                            for key in ("trace_sha256","image_sha256"):
                                self.assertEqual(record[key],prior[key])
                            totals["prior_archives"]+=1
                results=list(panel.replay(path))
                self.assertEqual(len(results),20*len(head["data"]))
                totals["packets"]+=len(results)
                found={(r["case"],r["layout"],r["method"],r["reader"]):r for r in results}
                for (case,layout,method,reader),r in found.items():
                    if reader=="inverse":
                        if paired:
                            prior=outcomes[case,layout,method]
                            volatile={"times","peak","arm"}
                            self.assertEqual({k:v for k,v in prior.items() if k not in volatile},
                                             {k:r[k] for k in prior if k not in volatile})
                            totals["prior_packets"]+=1
                        continue
                    grouped=found[case,layout,method,"segments"]
                    charge=r["local_read_bytes"]+r["table_writes"]
                    if reader=="funded":
                        self.assertLessEqual(charge,grouped["local_read_bytes"])
                        totals["strict"]+=int(charge<grouped["local_read_bytes"])
                    if reader=="compact":
                        higher=charge>grouped["local_read_bytes"]
                        self.assertEqual(higher,case=="scarce")
                        totals["loss"]+=int(higher)
        self.assertEqual(totals,dict(archives=34,prior_archives=26,packets=340,prior_packets=52,
                                     strict=32,loss=4))


if __name__=="__main__":
    unittest.main()
