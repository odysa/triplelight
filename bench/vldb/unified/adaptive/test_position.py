"""Independent endpoint-occurrence, shape and malformed-input controls."""
from collections import Counter
from itertools import product
from pathlib import Path
import tempfile
import unittest

from page_check import TRIPLE
import position_check as positions


class Positions(unittest.TestCase):
    def test_all_shifts_against_explicit_occurrences(self):
        cells=list(product(range(3),repeat=2))
        for mask in range(1,1<<len(cells)):
            pairs=[e for i,e in enumerate(cells) if mask>>i&1]
            subjects=[x for x,_ in pairs]
            objects=sorted(y for _,y in pairs)
            labels=sorted(set(objects))
            ids={o:i for i,o in enumerate(labels)}
            rows=[[ids[y] for x,y in pairs if x==s] for s in sorted(set(subjects))]
            counts=[objects.count(y) for y in labels]
            for reverse in [False,True]:
                direct=sum(1<<i for i in range(len(pairs))
                           if sorted(zip(subjects,objects[i:]+objects[:i]))==pairs)
                self.assertEqual(positions.shifts(rows,counts),direct)
                objects.reverse()
                counts.reverse()
                rows=[[len(labels)-1-y for y in row] for row in rows]

    def test_charge_and_decode(self):
        for tag,n,dims,data,cost in [
            (8,8,(4,2),[],0),
            (9,17,(5,4),[2],1),
            (10,17,(4,5),[1],1),
            (11,4,(2,3),[0b110011],1),
            (12,8,(8,4),[0b10101010,0b11001100],2),
            (13,8,(4,8),[0b10101010,0b11001100],2),
            (16,8,(8,8),[],0),
            (20,8,(8,8),[],0),
            (24,8,(8,8),[2],1),
            (28,8,(8,8),[2],1),
        ]:
            mode,pairs,size=positions.decode(bytes([tag,*data]),n,dims)
            self.assertIn(mode,positions.SHAPES)
            self.assertEqual(size,cost+1)
            self.assertEqual(len(set(pairs)),n)
            self.assertLessEqual(positions.costs(pairs,dims,"aligned"),cost)
            self.assertEqual(tuple(len(set(x)) for x in zip(*pairs)),dims)

    def test_reject_noncanonical_bodies(self):
        for malformed in [[12],[11,0x80],[17,0],[24,8],[32]]:
            with self.assertRaises(ValueError):
                positions.decode(bytes(malformed),8,(3,2))

    def test_equal_margins_are_insufficient(self):
        with tempfile.TemporaryDirectory() as tmp:
            expected=None
            for case in ("cycle","switch","shuffle"):
                path=Path(tmp)/case
                positions.fixture(path,case)
                rows=list(TRIPLE.iter_unpack(path.read_bytes()))
                self.assertEqual(rows,sorted(set(rows)))
                margins=[Counter(v) for v in zip(*rows)]
                if expected is None:
                    expected=margins
                self.assertEqual(margins,expected)
                pairs=[(s,o) for s,_,o in rows[:128]]
                self.assertEqual(positions.costs(pairs,(64,64),"products"),96)
                self.assertEqual(positions.costs(pairs,(64,64),"aligned"),
                                 1 if case=="cycle" else 96)

    def test_registered_counts_and_regressions(self):
        import axis_panel
        import degree_panel
        root=Path(__file__).resolve().parent/"evidence"
        cases={}
        for packet in sorted(root.glob("positions-*-v37.jsonl")):
            for row in axis_panel.replay(packet):
                key=row["case"],row["layout"],row["k"]
                self.assertNotIn(key,cases)
                cases[key]=row
        self.assertEqual(len(cases),102)
        def body(name,k):
            return cases[name,"aligned",k]["body"]
        self.assertEqual(body("braid",128),0)
        self.assertEqual(body("cycle",128),512)
        self.assertEqual(body("switch",128),49152)
        self.assertEqual(body("shuffle",128),49152)
        self.assertEqual(body("cycle",256),57344)
        self.assertEqual(cases["citations","aligned",128]["coupled"],0)
        counts=[]
        direct=0
        for packet in sorted(root.glob("margins-*-v37.jsonl")):
            for row in degree_panel.replay(packet):
                counts.append(row["queries"])
                if row["task"]!="rows":
                    self.assertEqual(row["decoded"],0)
                    direct+=row["queries"]
        self.assertEqual((len(counts),sum(counts),direct),(390,2280,1824))


if __name__=="__main__":
    unittest.main()
