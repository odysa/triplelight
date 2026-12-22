"""Raw band scheduling controls independent of the Rust scanner."""
from collections import Counter
from itertools import product
from pathlib import Path
import tempfile
import unittest

import sweep_check as model
import sweep_panel as panel


class TestSweep(unittest.TestCase):
    def test_all_small_ragged_band_transitions(self):
        for masks in product(range(1,8),repeat=3):
            edges=[(i,j) for i,mask in enumerate(masks) for j in range(3) if mask>>j&1]
            for b in range(3):
                physical=sorted((x>>b,y,x) for x,y in edges)
                bands={g for g,_,_ in physical}
                ordinals=[(g,y) for g,y,_ in physical]
                for k in range(4):
                    tags,_,cost=model.census(edges,[3,len({y for _,y in edges})],b,k,panel.BYTES)
                    self.assertEqual(tags,len(set(ordinals)))
                    moved=skipped=0
                    for g in bands:
                        first=[i for i,(h,y) in enumerate(ordinals)
                               if h==g and ordinals.index((h,y))==i]
                        jumps=[(j>>k)-(i>>k) for i,j in zip(first,first[1:])]
                        moved+=sum(d>0 for d in jumps)
                        skipped+=sum(jumps)
                    self.assertEqual((cost["changes"],cost["crossed"]),(moved,skipped))
                    self.assertLessEqual(skipped,cost["bits"])

    def test_oversized_word_and_disjoint_or_shared_ids(self):
        rows=[(x,y) for x,_,y in panel.generated("overflow")]
        n,price,reverse=model.census(rows,[2,len(rows)],10,True,panel.BYTES)
        self.assertEqual((n,price,reverse["segments"]),(65536,Counter(oversized=1,fallback=2),65536))
        parts={0:[(0,2),(0,3)],1:[(1,2),(2,3)],2:[(1,4)]}
        self.assertEqual(model.coverage(parts,0),dict(heads=4,ties=1,tails=2))
        self.assertEqual(model.coverage(parts,1),dict(heads=5,ties=2,tails=4))

    def test_max_id_and_permutation_packet(self):
        with tempfile.TemporaryDirectory() as tmp:
            path,data=panel.fixture("extreme",None,Path(tmp),None)
            rows=list(panel.generated("extreme"))
            self.assertEqual(data["rows"],len(rows))
            self.assertIn((1<<64)-1,rows[-1])
            packet=panel.packet(path,len(rows))
            self.assertEqual(len(packet),58)
            self.assertEqual(packet[-7:],[[i,0,0] for i in (0,1,2,3,4,5,5)])
            self.assertEqual(len(panel.encode(packet)),24*58)

    def test_replay_all_budgets_physical_layouts_and_plans(self):
        import axis_panel
        evidence=Path(__file__).resolve().parent/"evidence"
        panels=dict(anchors=panel.CASES,bands=("ontology","citations","shared","disjoint","ragged"),
                    one=("citations","dense","shared","ragged","overflow"),
                    wide=("citations","dense","shared","ragged","overflow"),
                    zero=("citations","shared","ragged","overflow"))
        baseline={}
        images={}
        counts=Counter()
        for label,names in panels.items():
            for name in names:
                path=evidence/f"sweep-{name}-{label}-v55.jsonl.gz"
                records=axis_panel.records(path)
                header,image=next(records),next(records)
                records.close()
                self.assertEqual((header["revision"],header["binary"]),
                    ("0b6ae4db34c57ab9818b7af56a6c6262ba6c87fb",
                     "a935fd40e193ccc1da6ea10490b2c783993249f81b37e76da4a76e6f92354bb2"))
                self.assertEqual((header["case"],header["layout"],header["budget"]),
                    (name,"anchors" if label=="zero" else label,0 if label=="zero" else panel.BYTES))
                if label=="anchors":
                    images[name]=image["sha256"]
                elif label=="zero":
                    self.assertEqual(image["sha256"],images[name])
                identity=(header["data"]["dump_sha256"],header["trace_sha256"])
                self.assertEqual(identity,baseline.setdefault(name,identity))
                rows={(r["index"],r["plan"]):r for r in panel.replay(path)}
                self.assertEqual(len(rows),232)
                counts["images"]+=1
                counts["requests"]+=len(rows)
                for (i,plan),row in rows.items():
                    truth=(row["rows"],row["fold"])
                    self.assertEqual(truth,baseline.setdefault((name,i),truth))
                    if label=="zero":
                        self.assertEqual(row["band_peak"],0)
                    if row["kind"]!="full" or plan!="Combined":
                        continue
                    control=rows[i,"Current"]
                    counts["queue_regressions"]+=int(row["heap"]>control["heap"])
                    cost=row["read_bytes"]+row["band_writes"]
                    counts["traffic_regressions"]+=int(cost>control["read_bytes"])
                    counts["oversize"]+=row["band_oversized"]
                    counts["refused"]+=row["band_refused"]
        self.assertEqual(counts,dict(images=28,requests=6496,queue_regressions=25,
                                     traffic_regressions=27,oversize=3,refused=492))


if __name__=="__main__":
    unittest.main()
