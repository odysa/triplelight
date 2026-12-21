"""Independent coverage, cycle decoding and equal-degree controls."""
from collections import Counter
from itertools import product
import unittest

import position_check
import repair_check


class Repair(unittest.TestCase):
    def test_minimum_against_explicit_all_phases(self):
        cells=list(product(range(3),repeat=2))
        for mask in range(1,1<<len(cells)):
            pairs=[e for i,e in enumerate(cells) if mask>>i&1]
            n=len(pairs)
            bits=(n-1).bit_length()
            subjects=[x for x,_ in pairs]
            objects=sorted(y for _,y in pairs)
            labels=sorted(set(objects))
            ids={o:i for i,o in enumerate(labels)}
            rows=[[ids[y] for x,y in pairs if x==s] for s in sorted(set(subjects))]
            counts=[objects.count(y) for y in labels]
            choices=[]
            for targets in [objects,objects[::-1]]:
                for i in range(n):
                    actual=set(zip(subjects,targets[i:]+targets[:i]))
                    moves=len(set(pairs)-actual)
                    choices.append(((bits*moves+7)//8+int(i!=0),moves))
            self.assertEqual(repair_check.best(rows,counts),min(choices))

    def test_reconstruct_both_orders_from_cycle_leaders(self):
        # The word 3,1,6,2,5 represents (3 1)(6 2 5).
        code=sum(x<<(3*i) for i,x in enumerate([3,1,6,2,5]))
        result=[0,3,5,1,4,6,2,7]
        self.assertEqual(repair_check.permutation(8,5,code),result)
        for reflected in [False,True]:
            for turn in [0,5]:
                tag=(5<<4)+4*reflected+8*(turn>0)
                body=bytes([tag])+bytes([turn])*(turn>0)+code.to_bytes(2,"little")
                mode,pairs,size=position_check.decode(body,8,(8,8))
                self.assertEqual(mode,"patched")
                self.assertEqual(size,len(body))
                self.assertEqual(pairs,[(i,(turn-1-y if reflected else turn+y)%8)
                                        for i,y in enumerate(result)])

    def test_invalid_moved_support(self):
        for n,r,v in [(4,0,0),(5,2,6),(4,2,0),(4,2,4),(4,3,0b110001)]:
            with self.assertRaises(ValueError):
                repair_check.permutation(n,r,v)

    def test_irregular_margins_and_duplicate_predicted_edges(self):
        for index in [0,1]:
            pairs=sorted(repair_check.block("parallel",index))
            self.assertEqual(len(set(pairs)),128)
            self.assertEqual(Counter(Counter(x).most_common()[0][1] for x in zip(*pairs)),{2:2})
            moves=[]
            self.assertEqual(position_check.costs(pairs,(96,96),"repaired",moves),34)
            self.assertEqual(moves,[2])

    def test_switch_budget(self):
        for k in range(33):
            pairs=sorted(repair_check.block("sweep",k))
            for values in zip(*pairs):
                self.assertEqual(Counter(values),{v:2 for v in range(64)})
            self.assertEqual(len(set(pairs)),128)
            proposed=position_check.costs(pairs,(64,64),"repaired")
            self.assertLessEqual(proposed,position_check.costs(pairs,(64,64),"aligned"))

    def test_recorded_larger_switches_and_degree_answers(self):
        from pathlib import Path
        import axis_panel
        import degree_panel
        root=Path(__file__).resolve().parent/"evidence"
        rows={}
        for f in sorted(root.glob("repair-*-v38.jsonl")):
            for d in axis_panel.replay(f):
                key=(d["case"],d["k"],d["layout"])
                self.assertNotIn(key,rows)
                rows[key]=d
        self.assertEqual(rows["switch",128,"repaired"]["support"],{"2":512})
        self.assertEqual(rows["sweep",128,"repaired"]["support"],{str(2*i):16 for i in range(1,33)})
        self.assertEqual(rows["parallel",128,"repaired"]["moved"],1024)
        self.assertEqual(rows["shuffle",128,"repaired"]["patched"],0)
        self.assertEqual(rows["cycle",256,"repaired"]["support"],{"2":256})
        count=0
        for f in sorted(root.glob("repaired-degrees-*-v38.jsonl")):
            for d in degree_panel.replay(f):
                if d["task"]!="rows":
                    self.assertEqual(d["decoded"],0)
                count+=d["queries"]
        self.assertEqual((len(rows),count),(140,1400))


if __name__=="__main__":
    unittest.main()
