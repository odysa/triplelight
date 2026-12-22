"""Independent receipt rejection tests for the ranked-translation panel."""
import unittest

from role_check import OUT,audit,verify


class Translation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        data=audit("citations",OUT)
        key=("compose","pso",None,352_807,"refund")
        cls.base=data["off"][key]["match"]
        cls.table=data["table"][key]["match"]

    def test_excess_heap_charge_and_false_hits_are_rejected(self):
        verify(self.table,self.base,"table")
        for i,bad in [(0,0),(4,353000),(7,353000),(8,353000),(10,353000)]:
            stats=list(self.table["roles"])
            stats[i]=bad
            with self.subTest(i=i),self.assertRaises(ValueError):
                verify(self.table|dict(roles=stats),self.base,"table")

    def test_payments_and_held_work_cannot_drift(self):
        for key in ("trace","offer"):
            trace=list(self.table[key])
            trace[1]+=1
            with self.subTest(key=key),self.assertRaises(ValueError):
                verify(self.table|{key:trace},self.base,"table")


if __name__=="__main__":
    unittest.main()
