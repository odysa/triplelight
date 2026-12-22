"""Check dense probes, sparse fallback and stationary image identity."""
from collections import Counter
from pathlib import Path
import tempfile
import unittest

import dense_check as model
import sweep_panel


class Dense(unittest.TestCase):
    def test_exhaustive_small_domains_and_virtual_terminal(self):
        for height in range(1,11):
            for mask in range(1,1<<height):
                rows=[x for x in range(height) if mask&(1<<x)]
                calls,reads=model.probes(height,rows)
                runs=sum(not mask&(1<<x) and (x==0 or mask&(1<<(x-1))!=0) for x in range(height))
                self.assertEqual(calls,runs)
                self.assertLessEqual(reads,runs*len(rows).bit_length())

    def test_decision_is_strict(self):
        for missing,expected in [(0,0),(15,113),(16,0),(17,0)]:
            rows=list(range(missing,128))
            full,search=model.columns(128,{1:rows})
            self.assertEqual(search["search_entries"],expected)
            self.assertEqual(full["full_entries"],0 if missing else 128)

    def test_sparse_and_dense_partitions(self):
        expected=Counter()
        for name in ("pinhole","edges","striped","break","streak","rescue"):
            with tempfile.TemporaryDirectory() as tmp:
                path,meta=model.fixture(name,None,Path(tmp),None)
                self.assertEqual(path.stat().st_size,24*meta["rows"])
                self.assertEqual(len(sweep_panel.packet(path,meta["rows"])),58)
                expected[name]=meta["rows"]
        self.assertEqual(expected,dict(pinhole=199945,edges=199679,striped=112578,
                                      streak=187434,rescue=491520,**{"break":57825}))

    def test_cost_control(self):
        full=[(x,y) for x in range(256) for y in range(7)]
        rows,columns=model.census(full,256,10,8,sweep_panel.BYTES)
        self.assertEqual(rows["Combined"]["links"],1792)
        self.assertEqual(rows["Combined"]["traffic"],4*(2*1792+256)+8*28+80*1792)
        for plan in ("Rectangles","Missing","Search"):
            self.assertEqual(rows[plan]["links"],0)
            self.assertEqual(rows[plan]["traffic"],0)
            self.assertEqual(columns[plan]["full_entries"],len(full))
            self.assertEqual(columns[plan]["traffic"],0)

    def test_prior_images_and_dense_bounds(self):
        import axis_panel
        import dense_panel
        evidence=Path(__file__).resolve().parent/"evidence"
        specs=[
            ("anchors","anchors",16777216,"mixture ontology citations dense shared disjoint ragged overflow extreme pinhole streak edges striped rescue break"),
            ("bands","bands",16777216,"ontology citations shared disjoint ragged pinhole striped"),
            ("one","one",16777216,"citations dense shared ragged overflow"),
            ("wide","wide",16777216,"citations dense shared ragged overflow pinhole streak edges striped rescue break"),
            ("zero","anchors",0,"citations shared ragged overflow dense pinhole rescue"),
            ("none","wide",0,"dense pinhole rescue"),
        ]
        counts=Counter()
        images={}
        for label,layout,cap,cases in specs:
            for name in cases.split():
                path=evidence/f"dense-{name}-{label}-v58.jsonl.gz"
                head,image,*_=axis_panel.records(path)
                self.assertEqual((head["revision"],head["binary"],head["case"],head["layout"],
                                  head["budget"]),("79e1fbb6b79f2b282c1b0e51b4077236f9d80ba1","459d1994a63a3ef5d17041a02905bd040acd54fb74c4a22d890562d4c2d91d9b",name,layout,cap))
                key=(name,layout)
                self.assertEqual(images.setdefault(key,image["sha256"]),image["sha256"])
                counts["cases"]+=1
                rows={(r["index"],r["plan"]):r for r in dense_panel.replay(path)}
                self.assertEqual(len(rows),232)
                counts["queries"]+=len(rows)
                if (label in ("anchors","bands","one","wide") and name in sweep_panel.CASES
                    or label=="zero" and name in ("citations","shared","ragged","overflow")):
                    old=evidence/f"sweep-{name}-{label}-v55.jsonl.gz"
                    previous,control,*_=axis_panel.records(old)
                    self.assertEqual(previous["data"],head["data"])
                    self.assertEqual(previous["trace_sha256"],head["trace_sha256"])
                    self.assertEqual(control["sha256"],image["sha256"])
                    counts["prior"]+=1
                    for prior in sweep_panel.replay(old):
                        if prior["plan"]=="Combined":
                            actual=rows[prior["index"],prior["plan"]]
                            for field,value in prior.items():
                                if field not in ("times","controls"):
                                    self.assertEqual(actual[field],value)
                            self.assertGreaterEqual(actual["controls"],prior["controls"])
                            counts["checks"]+=1
                for (i,plan),item in rows.items():
                    if plan!="Search" or item["kind"]!="full":
                        continue
                    old=rows[i,"Combined"]
                    plain=rows[i,"Missing"]
                    def cost(event):
                        return event["read_bytes"]+event["band_writes"]
                    self.assertLessEqual(item["band_fallback"],old["band_fallback"])
                    self.assertLessEqual(cost(item),cost(plain))
                    counts["full"]+=1
                    counts["fewer"]+=int(item["local_reads"]<old["local_reads"])
                    counts["links"]+=int(item["band_links"]<old["band_links"])
                    counts["lower"]+=int(cost(item)<cost(old))
                    counts["higher"]+=int(cost(item)>cost(old))
                    counts["benefit"]+=int(cost(item)<cost(plain))
                    counts["rescue"]+=int(item["band_fallback"]<old["band_fallback"])
                    counts["peak"]+=int(item["band_peak"]>old["band_peak"])
                    counts["omissions"]+=int(item["holes"]>0)
                    counts["search"]+=int(item["search_calls"]>0)
        self.assertEqual(counts,dict(cases=48,queries=11136,prior=28,checks=1624,
                                     full=288,fewer=117,links=45,lower=108,higher=0,
                                     benefit=66,rescue=12,peak=6,omissions=45,search=66))


if __name__=="__main__":
    unittest.main()
