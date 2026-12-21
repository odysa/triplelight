"""Adversarial paired degree requests and independent merge certificates."""
import json
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import degree_panel
import natural_check
import page_check


class Natural(unittest.TestCase):
    def test_static_order_predicts_tournament_comparisons(self):
        for n in range(1,7):
            for values in product(range(3),repeat=n):
                groups=[]
                for i,x in enumerate(values):
                    if not i or x<values[i-1]:
                        groups.append([])
                    groups[-1].append(x)
                r=len(groups)
                # Recompute every ancestor of each retired occurrence.
                leaves=[None]*r+[list(row) for row in groups]
                tree=[None]*(2*r)
                matches=duels=0
                def duel(j):
                    nonlocal matches,duels
                    matches+=1
                    left,right=tree[2*j:2*j+2]
                    if None in (left,right):
                        tree[j]=right if left is None else left
                    else:
                        duels+=1
                        tree[j]=min(left,right,key=lambda k:(leaves[k][0],k))
                for j in range(r,2*r):
                    tree[j]=j
                for j in range(r-1,0,-1):
                    duel(j)
                while tree[1] is not None:
                    k=tree[1]
                    leaves[k].pop(0)
                    if not leaves[k]:
                        tree[k]=None
                    k//=2
                    while k:
                        duel(k)
                        k//=2
                self.assertEqual(natural_check.tournament(groups),(matches,duels))

    def test_equal_degrees_different_number_of_descents(self):
        with TemporaryDirectory() as d:
            for name in degree_panel.RUNS:
                raw=Path(d)/name
                degree_panel.fixture(raw,name)
                with raw.open("rb") as stream:
                    rows=list(page_check.TRIPLE.iter_unpack(stream.read(128*24)))
                profile=natural_check.profile(13,[(s,o) for s,_,o in rows],1)
                self.assertEqual((profile.lists,profile.keys,profile.n),(64,128,128))
                self.assertEqual(profile.runs,int(name[4:]))
                for requests in [set(),{(13,0)},{(13,2)},{(13,0),(13,2)}]:
                    bill=natural_check.bill()
                    profile.add(requests,bill)
                    self.assertEqual(bill["peer_rows"],128*int((13,0) in requests))
                    self.assertEqual(bill["target_rows"],128*int((13,2) in requests))
                    self.assertEqual(bill["refills"]+bill["active_runs"],bill["target_rows"])

    def test_retained_inverse_and_direct_same_images(self):
        root=Path(__file__).resolve().parent/"evidence"
        def archives(path):
            header,*rows=map(json.loads,path.read_text().splitlines())
            return [(r["case"],r["k"],r["layout"],header["data"][r["case"]]["dump_sha256"],r["image_sha256"])
                    for r in rows if r.get("task")=="build"]

        trials={}
        verified=0
        for path in sorted(root.glob("natural-*-v41.jsonl")):
            if "-runs-" not in path.name:
                rootname="joint-degrees-" if "-128-" in path.name else "joint-"
                old=path.with_name(path.name.replace("natural-",rootname).replace("-v41","-v40"))
                current=archives(path)
                self.assertEqual(current,archives(old))
                verified+=len(current)
            for r in degree_panel.replay(path):
                key=r["case"],r["k"],r["layout"],r["task"]
                self.assertNotIn(key,trials)
                trials[key]=r
        self.assertEqual((verified,len(trials)),(78,342))
        self.assertEqual(sum(r["queries"] for r in trials.values()),1800)
        for (case,k,arm,task),r in trials.items():
            if task!="natural":
                continue
            before=trials[case,k,arm,"infer"]
            self.assertEqual((r["decoded"],r["generated_slots"],r["rank_reads"]),(0,0,0))
            self.assertEqual(r["run_events"],before["generated_slots"])
            self.assertEqual(r["bytes"],before["bytes"])
        for name in degree_panel.RUNS:
            r=trials[name,128,"occurrences","natural"]
            pieces=int(name[4:])
            if pieces==1:
                self.assertEqual(r["run_events"],0)
                continue
            self.assertEqual((r["target_rows"],r["active_runs"]),(98_304,768*pieces))
        local=trials["wide",128,"occurstrict","natural"]
        self.assertEqual(local["local_read_bytes"],417_505_173)
        self.assertGreater(local["local_read_bytes"],trials["wide",128,"fixstrict","natural"]["local_read_bytes"])
        control=trials["citations",128,"occurstrict","infer"]
        self.assertGreater(trials["citations",128,"occurstrict","natural"]["peak_run_bytes"],control["peak_rank_bytes"])


if __name__=="__main__":
    unittest.main()
