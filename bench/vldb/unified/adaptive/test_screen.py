"""Independent masks, query boxes, ranking and malformed ledgers."""
from collections import Counter
from itertools import product
from pathlib import Path
import struct
import tempfile
import unittest

import page_check
import screen_check as screen
import screen_panel as panel


class TestProjection(unittest.TestCase):
    def test_every_virtual_subset_of_unsigned_corners(self):
        for lo in (0,(1<<63)-2,(1<<64)-4):
            rows=[(lo+i,j,k) for i,j,k in ((0,3,1),(1,2,2),(2,1,0),(3,0,3))]
            fields=list(zip(*rows))
            for height in range(7):
                node=screen.Node(0,(87,(lo,0,0),(lo+3,3,3)),4,height)
                options=list(screen.candidates(node,fields,0))
                node.select(fields,0)
                expected={}
                for option in options:
                    score=0
                    for p in product(range(4),repeat=3):
                        row=lo+p[0],p[1],p[2]
                        for pattern in range(1,8):
                            fixed={i:row[i] for i in screen.indexes(pattern)}
                            box=screen.clipped(node,fixed,None)
                            hit=option.allows(node.low,box)
                            if row in rows:
                                self.assertTrue(hit)
                            score+=int(hit)*64**3
                    self.assertEqual(score,option.score)
                    expected[option.tag]=score
                for name,tags in screen.TAGS.items():
                    best=min([screen.FULL,*(expected[t] for t in tags)])
                    self.assertEqual(node.choices[name].score,best)
                    bill=Counter()
                    raw=node.encode(name,bill)
                    self.assertEqual(len(raw),56)
                    self.assertEqual(bill["mask_accepts"],best)

    def test_wide_interval_and_tied_singleton(self):
        for h in range(7):
            rows=[(0,0,0),((1<<64)-1,0,(1<<64)-1)]
            node=screen.Node(0,(182,rows[0],rows[1]),2,h)
            node.select(list(zip(*rows)),0)
            self.assertEqual(screen.room(*rows,h),(1,106-6*h))
            self.assertLess(node.choices["best"].score,screen.FULL)
            for name in screen.TAGS:
                self.assertEqual(len(node.encode(name,Counter())),56)
            one=screen.Node(0,(96,*[rows[0]]*2),1,h)
            one.select([(0,)]*3,0)
            self.assertEqual(one.choices,dict.fromkeys(panel.PORTFOLIO,screen.EMPTY))

    def test_query_order_and_absent_object(self):
        with tempfile.TemporaryDirectory() as tmp:
            for case in panel.CONTROL:
                path=Path(tmp)/case
                meta=panel.fixture(path,case)
                samples=meta["samples"]
                raw=path.read_bytes()
                self.assertEqual(len(raw),24*meta["rows"])
                rows=list(page_check.TRIPLE.iter_unpack(raw))
                self.assertEqual(rows,sorted(set(rows)))
                for s,p,o,miss in samples:
                    self.assertIn((s,p,o),rows)
                    self.assertNotIn((s,p,miss),rows)
                calls=list(screen.queries(samples))
                self.assertEqual(len(calls),120)
                self.assertEqual(calls[0][0],(0,0,"hit"))
                self.assertEqual(calls[-1][0],(5,3,"seek"))

    def test_misaligned_root_and_source_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            raw,image=Path(tmp)/"rows",Path(tmp)/"image"
            raw.write_bytes(struct.pack("<6Q",0,0,0,1,0,1))
            image.write_bytes(bytes(140))
            with self.assertRaises((ValueError,AssertionError,RuntimeError)):
                screen.Tree(raw,image,2,1,[])

    def test_replay_and_previous_regressions(self):
        import axis_panel
        import screen_panel
        evidence=Path(__file__).resolve().parent/"evidence"
        schedule=((30,("rounded",)),(73,("rankgap",)),(128,("witness","real","skew","wide")),
                  (129,("boundary","interleave")),(249,("challenge",)),
                  (256,("control","ranks","excess","real","skew","wide")))
        def earlier(ledger,arm):
            for row in axis_panel.records(ledger):
                if row.get("arm",row.get("layout"))==arm and row["task"] in ("build","peek_physical"):
                    yield row
        n=Counter()
        for cap,tags in schedule:
            for tag in tags:
                path=evidence/f"screen-{tag}-{cap}-v51.jsonl.gz"
                head=next(axis_panel.records(path))
                self.assertEqual((head["revision"],head["binary"]),
                                 ("8c29c25fe91da6ce779b023b722b121aa3f0ee53",
                                  "fa0be5d1e0eb7c384d59765701eea5bd8f95954dc2a3e3046e52ea8acb65ec55"))
                self.assertEqual(head["cap"],cap)
                self.assertEqual(head["prices"],[1,0,0,0] if cap in (30,249) else [1,1,1,1])
                n["ledgers"]+=1
                for report in screen_panel.replay(path):
                    n[report["task"]]+=report["requests"]
                    if report["task"]=="peek_physical":
                        n[report["arm"]]+=report["saved"]
                for row in axis_panel.records(path):
                    if row.get("task")=="build":
                        n["images"]+=1
                if tag=="control":
                    continue
                plain=earlier(path,"plain")
                best=earlier(path,"best")
                local=evidence/f"inline-{tag}-{cap}-b-v49.jsonl.gz"
                projected=evidence/f"inline-{tag}-{cap}-z-v49.jsonl.gz"
                for other in (local,projected):
                    self.assertEqual(head["data"],next(axis_panel.records(other))["data"])
                old=earlier(local,"occurrences")
                strict=earlier(projected,"occurstrict")
                for items in zip(plain,best,old,strict,strict=True):
                    self.assertEqual(len({(r["case"],r["task"]) for r in items}),1)
                    if items[0]["task"]=="build":
                        self.assertEqual(items[0]["image_sha256"],items[2]["image_sha256"])
                        n["old"]+=1
                        continue
                    for a,b,c,d in zip(*(r["events"] for r in items),strict=True):
                        for event in (b,c,d):
                            screen_panel.same(a,event,screen_panel.FIELDS)
                        screen_panel.same(a,c,("bytes","seeks","leaves","directory","images"))
                        n["compared"]+=1
                        n["lost"]+=int(a["bytes"]>d["bytes"])
                        n["still_lost"]+=int(b["bytes"]>d["bytes"])
                        n["rescued"]+=int(a["bytes"]>d["bytes"]>=b["bytes"])
        self.assertEqual((n["ledgers"],n["images"],n["old"]),(15,155,27))
        self.assertEqual((n["peek"],n["peek_physical"]),(18600,18600))
        self.assertEqual((n["compared"],n["lost"],n["still_lost"],n["rescued"]),(3240,337,185,152))
        self.assertEqual([n[name] for name in screen_panel.PORTFOLIO],[0,361,376,474,541])
