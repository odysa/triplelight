"""Independent overlap and endpoint-order checks for deferred predicate merges."""
from collections import Counter
from pathlib import Path
import tempfile
import unittest

import frontier_check as model
import sweep_panel


class Frontier(unittest.TestCase):
    def test_inclusive_maximal_id_intervals(self):
        hi=(1<<64)-1
        self.assertEqual(model.overlap(Counter({0:8,hi:16,hi+1:-24})),24)
        self.assertEqual(model.overlap(Counter({0:8,hi:8,hi+1:-16})),16)

    def test_disjoint_predicates_and_complete_interleaving(self):
        apart=list(model.generated("apart"))
        self.assertEqual(len(apart),49152)
        self.assertEqual(apart,sorted(set(apart)))
        self.assertEqual({p for _,p,_ in apart},set(range(64)))
        self.assertEqual(len({s for s,_,_ in apart}),64*256)
        with tempfile.TemporaryDirectory() as tmp:
            path,meta=model.fixture("weave",None,Path(tmp),None)
            self.assertEqual(meta["rows"],32768)
            self.assertEqual(len(sweep_panel.packet(path,meta["rows"])),58)

    def test_control_protocol_remains_unchanged(self):
        self.assertEqual(next(sweep_panel.schedule()),("proof",None))
        plan=list(sweep_panel.schedule(model))
        self.assertEqual(len(plan),11)
        self.assertEqual(plan[0],("runs",None))
        self.assertEqual(plan[1],("Turns","forward"))
        self.assertEqual(plan[-1],("Turns","reverse"))

    def test_prior_images_control_packets_and_pressure(self):
        import axis_panel
        import frontier_panel
        evidence=Path(__file__).resolve().parent/"evidence"
        specs=[
            ("anchors","anchors",16777216,"mixture ontology citations dense shared disjoint ragged overflow extreme"),
            ("bands","bands",16777216,"ontology citations shared disjoint ragged"),
            ("one","one",16777216,"citations dense shared ragged overflow"),
            ("wide","wide",16777216,"citations dense shared ragged overflow apart stair weave stacks"),
            ("zero","anchors",0,"citations shared ragged overflow"),
            ("fit4","wide",4096,"apart"),
            ("short4","wide",4095,"apart"),
            ("fit16","wide",16384,"stair"),
            ("short16","wide",16383,"stair"),
            ("raw96","bands",96,"apart"),
            ("woven","wide",4096,"weave stacks"),
            ("small","anchors",4096,"mixture ontology citations shared ragged"),
        ]
        counts=Counter()
        images={}
        for label,layout,cap,cases in specs:
            for name in cases.split():
                path=evidence/f"frontier-{name}-{label}-v57.jsonl.gz"
                head,image,forecast,*_=axis_panel.records(path)
                self.assertEqual((head["revision"],head["binary"],head["case"],head["layout"],
                                  head["budget"]),("afba669e96c227f10327b097f335d08bdb52a799","1039aa62086ccca74c5e0e557ac81b224a2e399a047fb287b82f191ae4a3ae8b",name,layout,cap))
                key=(name,layout)
                self.assertEqual(images.setdefault(key,image["sha256"]),image["sha256"])
                counts["images"]+=1
                rows={(r["index"],r["plan"]):r for r in frontier_panel.replay(path)}
                self.assertEqual(len(rows),290)
                counts["queries"]+=len(rows)
                if label in ("anchors","bands","wide","one","zero") and name in sweep_panel.CASES:
                    old=evidence/f"sweep-{name}-{label}-v55.jsonl.gz"
                    previous,control,*_=axis_panel.records(old)
                    self.assertEqual(previous["data"],head["data"])
                    self.assertEqual(previous["trace_sha256"],head["trace_sha256"])
                    self.assertEqual(control["sha256"],image["sha256"])
                    counts["prior"]+=1
                    for prior in sweep_panel.replay(old):
                        if prior["plan"] in ("Turns","Combined"):
                            actual=rows[prior["index"],prior["plan"]]
                            for field,value in prior.items():
                                if field!="times":
                                    self.assertEqual(actual[field],value)
                            counts["checks"]+=1
                for (i,plan),item in rows.items():
                    if plan!="Released" or item["kind"]!="full" or not item["heap"]:
                        continue
                    old=rows[i,"Combined"]
                    eager=rows[i,"Batch"]
                    self.assertLessEqual(item["heap"],old["heap"])
                    self.assertGreaterEqual(item["heap"],eager["heap"])
                    counts["schedules"]+=1
                    counts["above_turns"]+=int(item["heap"]>item["rows"])
                    counts["strict"]+=int(item["heap"]<old["heap"])
                    counts["refusal_reduction"]+=int(item["band_refused"]<old["band_refused"])
                    if item["order"].startswith("s") and label in ("fit4","fit16","short4","short16"):
                        bound=4096 if label.endswith("4") else 16384
                        self.assertEqual(forecast["subject_bound"],bound)
                        self.assertEqual(item["band_peak"],bound if cap>=bound else 0)
                        self.assertEqual(item["band_refused"],0 if cap>=bound else forecast["groups"])
        self.assertEqual(counts,dict(images=44,queries=12760,prior=28,checks=3248,
                                     schedules=124,above_turns=18,strict=70,
                                     refusal_reduction=2))


if __name__=="__main__":
    unittest.main()
