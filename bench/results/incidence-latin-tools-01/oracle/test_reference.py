"""Small negative tests of transcript decoding. Never opens a graph or worker."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parent))
import reference as r


TAG=1<<60
P,Q,C,X,Y,Z=range(TAG+1,TAG+7)


def transcript():
    marks=[["B",1,r.GRAPH,P,Q,64]]
    names=[(P,r.IRI[0]),(Q,r.IRI[1]),(C,"urn:c"),(X,"urn:x"),(Y,"urn:y"),(Z,"urn:z")]
    for k,n in zip((P,Q),r.EDGES):
        marks.append(["A",k,n,10,n,12*n+256,0,"a"*64,"b"*64])
    marks.append(["J",*r.TOTAL.values(),2,80])
    for k,n in r.TOTAL.items():
        for first in (0,1):
            marks.append(["W",k,first,n//2])
    seq=[dict(id="155",limit=2,offset=0),dict(id="158",limit=1,offset=0),
         dict(id="158",limit=3,offset=r.TOTAL["158"]+1)]
    for i,q in enumerate(seq):
        marks.append(["C",i,q["id"],q["offset"],q["limit"]])
    marks.extend([["T",k,s] for k,s in names])
    marks.append(["V",6,3,2])
    for side in (0,1):
        for j,term in enumerate((X,Y)):
            values=[X,C,term] if side==0 else [term,C,X]
            marks.append(["R",0,side,j,*values,0,0,2,j])
    for side in (0,1):
        marks.append(["R",1,side,0,X,C,Z,0,0,(1,2)[side],0])
    marks.append(["Z",3,6,12*sum(r.EDGES)+592,1024])
    return seq,marks


def raw(marks):
    return "".join("\t".join(map(str,row))+"\n" for row in marks).encode()


class Reference(unittest.TestCase):
    def test_lexical_and_numeric(self):
        seq,marks=transcript()
        result=r.parse(raw(marks),seq,False)
        self.assertEqual(result["pages.json"][0]["pages"][1]["rows"][-1],["urn:y","urn:c","urn:x"])
        self.assertEqual(result["ids.json"][1]["pages"][0]["rows"],[[X,C,Z]])
        self.assertEqual(result["pages.json"][2]["pages"][1]["rows"],[])
        self.assertEqual(result["stats.json"]["projected_rows"],6)

    def test_schema(self):
        self.assertEqual(r.cases((r.HERE/"cases.json").read_bytes(),True),r.FIXED)
        self.assertEqual(r.digest(r.HERE/"graph.json"),r.PIN)
        self.assertEqual(len(r.request(r.FIXED).splitlines()),10)
        for raw_case in [b'{}',b'[]',b'[{"id":"155","limit":false,"offset":0}]',
                         b'[{"id":"155","limit":1,"offset":0,"offset":0}]',
                         b'[{"id":"155","limit":1,"offset":9223372036854775808}]']:
            with self.assertRaises(ValueError):
                r.cases(raw_case,False)
        with self.assertRaises(ValueError):
            r.cases(r.wire(list(reversed(r.FIXED))),True)

    def test_crossed_address(self):
        seq,marks=transcript()
        next(row for row in marks if row[:4]==["R",1,0,0])[4]=Y
        with self.assertRaises(ValueError):
            r.parse(raw(marks),seq,False)

    def test_bad_degree_or_tail(self):
        for position in (8,9,10):
            seq,marks=transcript()
            next(row for row in marks if row[:4]==["R",0,0,1])[position]=999_999_999
            with self.assertRaises(ValueError):
                r.parse(raw(marks),seq,False)

    def test_bad_term_or_tag(self):
        for val in ("urn:c","<urn:x>","1bad:iri","urn:\tbad"):
            seq,marks=transcript()
            next(row for row in marks if row[:2]==["T",X])[2]=val
            with self.assertRaises(ValueError):
                r.parse(raw(marks),seq,False)

    def test_incomplete_and_unknown(self):
        seq,marks=transcript()
        for data in (raw(marks[:-1]),raw(marks)[:-1],raw(marks)+b"G\n"):
            with self.assertRaises(ValueError):
                r.parse(data,seq,False)

    def test_wrap_deduplication(self):
        _,marks=transcript()
        records=marks[:8]
        wraps=[dict(id=k,offset=n//2-1,limit=127) for k,n in r.TOTAL.items()]
        for i,row in enumerate(records):
            if row[0]=="W":
                row[3]-=1
        full=r.FIXED+wraps
        records.extend([["C",i,q["id"],q["offset"],q["limit"]] for i,q in enumerate(full)])
        pop,_=r.fields(raw(records))
        _,expanded,meta=r.header(pop,r.FIXED,True)
        self.assertEqual(expanded,full)
        self.assertEqual(len(meta["boundaries"]),4)


if __name__=="__main__":
    unittest.main()
