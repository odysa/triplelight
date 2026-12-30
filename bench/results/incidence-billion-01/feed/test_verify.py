"""Small independent digest and receipt checks. No worker or graph access."""
import hashlib
import io
from pathlib import Path
import struct
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parent))
import verify as v


P,Q=(1<<60)+2,(1<<60)+7


def predicate(n,sum64,xor64,seed):
    return dict(rows=n,checksum_rows=n,bytes=24*n,sum64=f"{sum64:016x}",xor64=f"{xor64:016x}",
                groups=1,max_degree=n,sha256=hashlib.sha256(seed).hexdigest())


def small(order):
    groups={str(P):predicate(3,90,8,b"p"+order.encode()),str(Q):predicate(4,50,4,b"q"+order.encode())}
    d=predicate(7,140,12,order.encode())
    return dict(**d,ok=True,version="v5-fullfeed-01",order=order,scope="P106+P279",
                manifest_sha256=v.MANIFEST,graph_rows=8,scanned_rows=7,batches=2,elapsed_ns=42,
                predicate_count=2,predicate_checksum_rows=7,predicates=groups,
                P106=dict(rows=3,id=str(P)),P279=dict(rows=4,id=str(Q)),
                largest_predicate=dict(id=str(Q),rows=4))


class Verify(unittest.TestCase):
    def setUp(self):
        self.overrides=patch.multiple(v,GRAPH=8,CALIBRATE={"P106":3,"P279":4})
        self.overrides.start()
        self.addCleanup(self.overrides.stop)

    def test_cross_order(self):
        a,b=map(v.check,[small("PSO"),small("POS")])
        v.compare(a,b)
        b["predicates"][str(P)]["xor64"]="0000000000000000"
        with self.assertRaises(ValueError):
            v.check(b)

    def test_repeated_order(self):
        a,b=map(v.check,[small("PSO"),small("PSO")])
        b["sha256"]="0"*64
        with self.assertRaises(ValueError):
            v.compare(a,b)

    def test_proof(self):
        item=v.check(small("POS"))
        proof=dict(triples=8,relations=[dict(predicate=int(k),edges=g["rows"],pos_sha256=g["sha256"])
                                      for k,g in item["predicates"].items()])
        v.slices(item,proof)
        proof["relations"][0]["pos_sha256"]="0"*64
        with self.assertRaises(ValueError):
            v.slices(item,proof)

    def test_wrong_scope_and_omission(self):
        for k,val in (("scope","full"),("rows",6),("ok",False),("scanned_rows",6),("predicate_count",0)):
            item=small("PSO")
            item[k]=val
            with self.assertRaises(ValueError):
                v.check(item)

    def test_consumer(self):
        raw=struct.pack("<QQQ",P,3,42)
        self.assertEqual(v.sink(io.BytesIO(raw)),dict(rows=1,bytes=24,sha256=hashlib.sha256(raw).hexdigest()))
        for b in (b"",raw[:-1],raw+b"x"):
            with self.assertRaises(ValueError):
                v.sink(io.BytesIO(b))


if __name__=="__main__":
    unittest.main()
