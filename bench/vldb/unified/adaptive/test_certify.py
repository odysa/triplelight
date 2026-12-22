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


if __name__=="__main__":
    unittest.main()
