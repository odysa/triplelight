"""Check the static activation model against a literal active set."""
from itertools import product
from operator import itemgetter
import random
import unittest

import page_check
import residual_check as model
import residual_panel


def simulate(strips,order):
    # Repeated linear minimum on the currently visible frontier.
    # Build rectangles bottom-up but expose each subtree only on a win.
    key=itemgetter(*order)
    level=[]
    columns=[]
    for i,strip in enumerate(strips):
        axes=list(zip(*strip))
        low=tuple(map(min,axes))
        high=tuple(map(max,axes))
        columns.append((len(strip),page_check.Descriptor(1,low,high)))
        level.append((key(low),i,[]))
    while len(level)>1:
        parents=[]
        for at in range(0,len(level),64):
            kids=level[at:at+64]
            low=tuple(map(min,zip(*(child[0] for child in kids))))
            parents.append((low,kids[0][1],kids))
        level=parents
    active={0:level[0]}
    queued={}
    peak=visits=1
    blocked=peak_rows=direct=0
    while active:
        low,index,kids=min(active.values())
        del active[index]
        if kids:
            for child in kids:
                active[child[1]]=child
            visits+=len(kids)
        else:
            limit=min(active.values())[0] if active else (model.MAX,)*3
            opening=index not in queued
            rows=sorted(map(key,strips[index])) if opening else queued.pop(index)
            remaining=[]
            for row in rows:
                if row>limit:
                    remaining.append(row)
                elif opening:
                    direct+=1
            if remaining:
                if opening:
                    blocked+=len(remaining)
                active[index]=(remaining[0],index,[])
                queued[index]=remaining
                visits+=1
        peak=max(peak,len(active))
        peak_rows=max(peak_rows,sum(map(len,queued.values())))
    return columns,dict(peak_pending_rows=peak_rows,peak_heads=peak,pushes=visits,
                        staged=blocked,direct=direct)


class ResidualTests(unittest.TestCase):
    def test_all_six_orders_crossing_tied_boxes_and_incomplete_directories(self):
        rng=random.Random(6101)
        rows=list(product(range(17),range(5),range(11)))
        for n,size in ((7,2),(112,7),(193,3),(391,2),(873,5)):
            choices=rng.sample(rows,n)
            strips=[choices[i:i+size] for i in range(0,n,size)]
            for order in model.ORDERS:
                leaves,counts=simulate(strips,order)
                estimate=model.expected(leaves,strips,order)
                self.assertEqual(estimate["common"],counts)
                self.assertEqual(sum(estimate["common"][k] for k in ("direct","staged")),n)

    def test_literal_rectangular_ranks_and_suffix_counts(self):
        for a,b,c in ((1,1,1),(5,9,13),(2,16,16),(17,5,5)):
            low=(9,4,0)
            high=tuple(x+n-1 for x,n in zip(low,(a,b,c)))
            universe=list(product(*(range(x,y+1) for x,y in zip(low,high))))
            for d,key in enumerate(reversed(universe)):
                for later in (d,d//2,int(d>0)):
                    if not later:
                        self.assertEqual(model.widths(low,high,key,later),[0]*5)
                        continue
                    def width(value):
                        return (value.bit_length()+7)//8
                    got=model.widths(low,high,key,later)
                    self.assertEqual(got[:4],[24,width(a*b*c-1),width(d),width(d-later)])
                    self.assertGreaterEqual(got[4],got[3])
            with self.assertRaises(ValueError):
                model.widths(low,high,high,1)

    def test_overflow_is_late_and_full_axes_are_safe(self):
        hi=model.MAX
        whole=(hi,)*3
        self.assertEqual(model.widths((0,)*3,whole,(hi,hi,hi-1),1),[24,24,1,0,0])
        self.assertEqual(model.widths((0,)*3,whole,(hi,0,0),4),[24,24,16,16,16])
        self.assertEqual(model.widths((0,)*3,whole,(hi-1,hi,hi),1),[24]*5)

    def test_recipe_is_reversible_and_rejects_invalid_layouts(self):
        runs=list(residual_panel.schedule())
        self.assertEqual(len(runs),72)
        self.assertEqual(runs[:36],[(i,p,-d) for i,p,d in runs[36:][::-1]])
        for mode,factor,cap in (("fixed",0,7),("fixed",3,4),("auto",4,5),("online",0,0)):
            with self.assertRaises(ValueError):
                residual_panel.checked(mode,factor,cap)


    def test_precomputed_schedule_and_all_pairs(self):
        from collections import Counter
        from pathlib import Path
        import axis_panel
        evidence=Path(__file__).resolve().parent/"evidence"
        specs=[
            ("auto","auto",256,0,"mixture ontology citations disjoint shared dense ragged skew many capacity distant boundary unbroken punctured scattered last"),
            ("monge","monge",256,0,"ontology citations shared skew punctured scattered"),
            ("online","online",256,0,"ontology citations shared skew punctured scattered"),
            ("rolling","rolling",256,0,"ontology citations shared skew punctured scattered"),
            ("fixed","fixed",256,16,"ontology citations shared skew unbroken punctured scattered last"),
            ("small","fixed",8,4,"extreme boundary last"),
            ("large","fixed",512,8,"unbroken punctured dense"),
        ]
        counts=Counter()
        sources={}
        for label,mode,cap,factor,names in specs:
            for name in names.split():
                path=evidence/f"residual-{name}-{label}-v61.jsonl.gz"
                head,build,*_=axis_panel.records(path)
                self.assertEqual((head["revision"],head["binary"]),("cc9b9df5ad4a98826e2c7d8618ec18f8d8e3fdc4","1e25c586971f0af180f42278f5b54c22c3b3adae95d8e9a7e236326f928f4246"))
                self.assertEqual((head["case"],head["mode"],head["cap"],head["factor"]),
                                 (name,mode,cap,factor))
                self.assertEqual(sources.setdefault(name,head["data"][name]),head["data"][name])
                rows={(r["order"],r["arm"]):r["counters"] for r in residual_panel.replay(path)}
                self.assertEqual(len(rows),36)
                counts["cases"]+=1
                counts["reads"]+=72
                for i in range(6):
                    counts["orders"]+=1
                    old,raw,box,upper,slack,shift=[rows[i,p] for p in model.PLANS]
                    self.assertEqual(old["file_read_bytes"],build["length"])
                    self.assertEqual(old["reopened"],0)
                    self.assertLess(raw["peak_queue_bytes"],old["peak_queue_bytes"])
                    for field in ("hold_writes","hold_peak_payload","peak_queue_bytes"):
                        self.assertLessEqual(slack[field],upper[field])
                        self.assertLessEqual(upper[field],box[field])
                        self.assertLessEqual(box[field],raw[field])
                        self.assertLessEqual(slack[field],shift[field])
                        self.assertLessEqual(shift[field],raw[field])
                    counts["blocked"]+=int(bool(old["staged"]))
                    counts["reduce"]+=int(slack["peak_queue_bytes"]<raw["peak_queue_bytes"])
                    counts["half"]+=int(2*slack["peak_queue_bytes"]<=old["peak_queue_bytes"])
                    counts["late"]+=int(upper["hold_writes"]<box["hold_writes"])
                    counts["subtract"]+=int(slack["hold_writes"]<upper["hold_writes"])
                    counts["pads"]+=int(shift["hold_writes"]>slack["hold_writes"])
                    counts["implied"]+=int(bool(slack["hold_widths"][0]))
                    counts["fallback"]+=int(bool(slack["hold_overflow"]))
        self.assertEqual(counts,{"cases":48,"reads":3456,"orders":288,"blocked":276,"reduce":246,"half":200,"late":88,"subtract":111,"pads":142,"implied":42,"fallback":47})
