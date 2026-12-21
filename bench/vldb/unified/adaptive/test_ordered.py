"""Independent raw-label checks of monotone intervals and accounting."""
from collections import Counter
from itertools import product
import unittest

import natural_check
import ordered_check


class Ordered(unittest.TestCase):
    def test_clipped_runs_with_projected_and_repeated_endpoints(self):
        ids=(0,7,(1<<64)-1)
        for mask in range(1,512):
            rows=[(s,o) for i,(s,o) in enumerate(product(ids,repeat=2)) if mask&(1<<i)]
            for target in (0,1):
                if len({e[target] for e in rows})<2:
                    continue
                physical=sorted(rows,key=lambda e:(e[1-target],e[target]))
                for axis in (None,0,2):
                    labels=ids if axis is not None else None
                    local=[(ids.index(s) if axis==0 else s,ids.index(o) if axis==2 else o) for s,o in rows]
                    profile=natural_check.profile(17,local,target)
                    for first in (0,2):
                        tested=Counter()
                        ordered_check.account(tested,profile,first)
                        clipped=ordered_check.clip(profile,local,axis,labels,(),None)
                        actual=Counter()
                        ordered_check.account(actual,profile,first,clipped)
                        self.assertEqual(actual,tested)
                        for key in ids:
                            for lower in (0,8,ids[-1]):
                                fixed=((first,key),)
                                selected=ordered_check.clip(profile,local,axis,labels,fixed,(2-first,lower))
                                bill=Counter()
                                ordered_check.account(bill,profile,first,selected)
                                hits=[i for i,edge in enumerate(physical)
                                      if edge[first//2]==key and edge[1-first//2]>=lower]
                                self.assertEqual([i for chain in selected[0] for _,i in chain],hits)
                                self.assertEqual(bill["chosen"],len(hits))
                                self.assertEqual(bill["slots"],len(rows))
                                self.assertEqual(bill["refills"]+bill["intervals"],len(hits))
                                if not hits:
                                    self.assertEqual((bill["cache_reads"],bill["cursor_bytes"]),(0,0))
                                if first!=2*target:
                                    self.assertEqual((bill["comparisons"],bill["updates"]),(0,0))

    def test_repeated_boundaries_and_rejected_owner_skip(self):
        class Descriptor:
            low=(0,17,0)
            high=(10,17,20)

        samples=[[5,17,0,12]]
        edges=[(0,0),(0,4),(1,4),(1,20)]
        profile=natural_check.profile(17,edges,1)
        forecast=ordered_check.Forecast(samples)
        forecast.capture([profile],Descriptor(),{17:edges},[0,10],0)
        report=forecast.payload()
        equal=report["full"][1]
        self.assertEqual((equal["runs"],equal["slots"],equal["intervals"]),(1,4,1))
        self.assertEqual((equal["updates"],equal["comparisons"]),(0,0))
        for rank,order in enumerate(ordered_check.ORDERS):
            for i,kind in enumerate(ordered_check.scale_panel.KINDS):
                data=report["peek"][5*rank+i]
                n={"pair":2,"seek":1}.get(kind,3)
                if 0 in order[:n]:
                    self.assertEqual(data["slots"],0)
                else:
                    self.assertEqual(data["slots"],4)

    def test_retained_paired_schedules_and_archive_digests(self):
        from pathlib import Path
        import json
        import axis_panel

        def archives(path):
            header,*events=map(json.loads,path.read_text().splitlines())
            return [(r["case"],r["k"],r["layout"],r["image_sha256"],header["data"][r["case"]]["dump_sha256"])
                    for r in events if r.get("task")=="build"]

        root=Path(__file__).resolve().parent/"evidence"
        trials={}
        for path in sorted(root.glob("ordered-*-v42.jsonl")):
            if "-runs-" in path.name:
                name=path.name.replace("ordered-","natural-").replace("v42","v41")
            else:
                name=path.name.replace("ordered-","joint-").replace("v42","v40")
            self.assertEqual(archives(path),archives(root/name))
            for r in axis_panel.replay(path):
                key=r["case"],r["k"],r["layout"]
                self.assertNotIn(key,trials)
                trials[key]=r
        self.assertEqual(len(trials),114)
        for kind,q in (("scan",684),("peek",13_680)):
            self.assertEqual(sum(row[kind]["queries"] for row in trials.values()),q)
        for key,r in trials.items():
            full=r["scan"]
            self.assertEqual(full["native"],full["reverse"])
            self.assertEqual(full["slots"],6*r.get("generated_slots",0))
            self.assertEqual(full["chosen"],full["slots"])
            self.assertEqual(full["after_rank_reads"],0)
            self.assertEqual(full["after_decoded"],full["before_decoded"])
        for k in (128,256):
            direct=trials["wide",k,"occurstrict"]["scan"]
            self.assertEqual(direct["slots"],6_000_000)
            self.assertGreater(direct["after_local_read_bytes"],
                               trials["wide",k,"fixstrict"]["scan"]["after_local_read_bytes"])
        self.assertEqual(trials["skew",128,"occurstrict"]["peek"]["higher_read_bytes"],6)
        self.assertEqual(trials["runs32",128,"occurrences"]["scan"]["comparisons"],368_640)


if __name__=="__main__":
    unittest.main()
