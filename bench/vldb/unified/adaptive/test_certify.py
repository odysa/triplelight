"""Small-world positive proofs, arithmetic boundaries and forged layer receipts."""
from collections import Counter
from copy import deepcopy
from itertools import product
from pathlib import Path
import tempfile
import unittest

import certify_check as proof
import certify_panel as panel
import screen_check as screen


def leaf(rows,begin=0):
    fields=list(zip(*rows))
    low=tuple(map(min,fields))
    high=tuple(map(max,fields))
    n=screen.Node(0,(80,low,high),len(rows),0)
    n.select(fields,0)
    n.begin=begin
    return n


class TestCertification(unittest.TestCase):
    def test_complete_missing_and_unknown_predicate(self):
        for hole in [None, (0,7,1)]:
            rows=[r for r in product(range(3),[7],range(4)) if r!=hole]
            for mixed in [False,True]:
                child=leaf(rows+[(1,8,1)]*mixed)
                root=screen.Node(0,(144,child.low,child.high),child.rows,1)
                root.children=[child]
                for name in panel.PORTFOLIO:
                    for mode in proof.MODES:
                        run=proof.Attempt(7,name,mode,{0:[(s,o) for s,_,o in rows]}, {})
                        for active in ((0,),(0,1)):
                            front=[dict.fromkeys(active,1),{}]
                            truth=[{y:1 for s,_,y in rows if s in active},{}]
                            bill=Counter()
                            io=proof.visits(run,root,front,truth,bill)
                            if mixed or mode in ("neighbors","reject"):
                                self.assertEqual(io["leaves"],1)
                            if mode=="cardinality" and not mixed and (not hole or len(active)>1):
                                self.assertEqual(io["leaves"],0)
                            if mixed:
                                self.assertFalse(bill["implied"])

    def test_predicate_gap_and_unsigned_extrema(self):
        top=proof.LIMIT
        rows=[(0,0,top),(top,top,0)]
        node=leaf(rows)
        for name in panel.PORTFOLIO:
            for side in [0,1]:
                for x,p,y in rows:
                    active=(x,y) if not side else (y,x)
                    def match(shape):
                        return all(any(a<=v<=b for a,b in buckets) for buckets,v
                                   in zip(shape[:2],active,strict=True))
                    self.assertTrue(any(map(match,proof.products(node,name,p,side))))
        gap=leaf([(0,0,0),(1,9,1)])
        gap.choices["probe"]=next(c for c in screen.candidates(gap,[(0,1),(0,9),(0,1)],0) if c.tag==2)
        self.assertFalse(list(proof.products(gap,"probe",5,0)))

    def test_weighted_schedule_and_mutation(self):
        with tempfile.TemporaryDirectory() as tmp:
            for case in ("chain","sibling","dense","punctured"):
                path,meta=panel.fixture(case,None,Path(tmp))
                trial=panel.trial(path,case)
                path.unlink()
                packet=trial[0]
                selected,_=panel.validate_packet(case,meta,packet)
                rounds,counts,oracle=proof.schedule(trial)
                self.assertEqual(selected,counts["accepted"])
                self.assertGreater(len(rounds),0)
                if case=="sibling":
                    self.assertEqual((len(selected),counts["layers"],oracle["optimum"]),(0,6,3))
                forged=deepcopy(packet)
                forged["distance"][0][0]=int(not packet["distance"][0][0])
                with self.assertRaises(ValueError):
                    panel.validate_packet(case,meta,forged)

    def test_monotonicity_checks_each_round(self):
        head=dict(bytes=88,images=8,directory=80,leaves=2,seeks=5,decoded=2,
                  arrival_digest=10,arrivals=2,layers=4,mass=1,accepted=[0],rounds=2)
        step=dict(selected=[[0,0]],frontier=[1,1],positions=[1,1],inserted=[1,1],
                  reached=[1,1],exhausted=[0,0],bytes=30,blocks=2,leaves=1)
        earlier=[head,step,step]
        panel.dominates(earlier,earlier)
        for mutation in (dict(bytes=31),dict(leaves=2),dict(positions=[2,1])):
            with self.assertRaises(ValueError):
                panel.dominates([head,dict(step,**mutation),step],earlier)
        with self.assertRaises(ValueError):
            panel.dominates([dict(head,arrival_digest=11),step,step],earlier)

    def test_all_receipts_preserve_training_layouts_and_demands(self):
        import axis_panel
        evidence=Path(__file__).resolve().parent/"evidence"
        schedule={16:{"trace":["chain","sibling"]},128:{"real":["ontology","citations"]},
                  255:{"punctured":["punctured"]},256:{"matrix":["dense","almost","hub"],
                    "degrees":["equal","unequal","varying"],"real":["ontology","citations"]}}
        classic={}
        for r in axis_panel.records(evidence/"reach-v25.jsonl"):
            if r.get("task")=="build":
                classic[r["case"]]=r
            elif r.get("task")=="reach_neighbors":
                classic[r["case"],"layers"]=r["events"][1:]
        totals=Counter()
        for k,jobs in schedule.items():
            for tag,names in jobs.items():
                path=evidence/f"certify-{tag}-{k}-v52.jsonl.gz"
                rows=axis_panel.records(path)
                head=next(rows)
                self.assertEqual((head["revision"],head["binary"]),
                    ("739f636e2933ebaba29dacccf0d18d722e8d2999",
                     "161fb860147cc65f856e71753706fe180580e4a2f0ed2d63fadb2c2ec24c3d02"))
                self.assertEqual((head["cap"],list(head["data"])),(k,names))
                builds={}
                if tag=="real":
                    for r in axis_panel.records(evidence/f"screen-real-{k}-v51.jsonl.gz"):
                        if r.get("task")=="build":
                            builds[r["case"],r["arm"]]=r["image_sha256"]
                for row in rows:
                    if row.get("task")!="build":
                        continue
                    case=row["case"]
                    totals["archives"]+=1
                    if tag=="real":
                        self.assertEqual(row["image_sha256"],builds[case,row["arm"]])
                        totals["training"]+=1
                    if case in classic and row["arm"]=="plain":
                        for key in ("packet","trace_sha256"):
                            self.assertEqual(row[key],classic[case][key])
                        self.assertEqual(head["data"][case]["dump_sha256"],classic[case]["dump_sha256"])
                        actual=row["forecast"]["methods"]["neighbors"]["rounds"]
                        for r,w in zip(actual,classic[case,"layers"],strict=True):
                            for key in ("selected","frontier","positions","inserted","reached","exhausted"):
                                self.assertEqual(r[key],w[key])
                        totals["packets"]+=1
                records=list(panel.replay(path))
                self.assertEqual(len(records),30*len(names))
                totals["outcomes"]+=len(records)
                outcomes={(r["case"],r["arm"],r["method"]):r for r in records}
                for name in names:
                    for layout in panel.PORTFOLIO:
                        def method(m):
                            return outcomes[name,layout,m]
                        previous=method("neighbors")
                        later=method("siblings")
                        if name=="sibling":
                            self.assertLess(later["leaves"],method("shared_output")["leaves"])
                        if name=="chain":
                            self.assertEqual(later["bytes"],previous["bytes"])
                            self.assertGreater(later["local_read_bytes"],previous["local_read_bytes"])
                        if name=="dense":
                            self.assertEqual(later["leaves"],0)
                            self.assertGreater(later["surplus"],0)
                            self.assertGreater(later["local_read_bytes"],previous["local_read_bytes"])
        self.assertEqual(totals,dict(archives=65,training=20,packets=8,outcomes=390))


if __name__=="__main__":
    unittest.main()
