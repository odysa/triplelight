"""Receipt checks around a retained callback transition."""
import unittest

from callback_check import OUT, audit, verify
from report_check import check


class CallbackPayment(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        old,new = audit("citations",OUT)["off"]
        key = ("compose","pso",None,352_807,"refund")
        cls.old,cls.row = old[key]["match"],new[key]["match"]
        cls.base = new[key]["off"]
        cls.goal = (cls.row["limit"],cls.row["groups"],cls.row["predicates"])

    def test_label_overshoot_is_observable(self):
        self.assertGreater(self.row["events"][2],0)
        self.assertLess(self.row["offer"][2],self.old["offer"][2])
        for i,bad in ((0,1<<36),(1,0),(2,1<<32),(3,0)):
            events = self.row["events"].copy()
            events[i] = bad
            with self.subTest(i=i), self.assertRaises(ValueError):
                check(self.row|{"events":events},self.base,self.goal,1<<30,checkpoint="callback")

    def test_fake_prefix_or_additional_rent_rejected(self):
        for name,i,bad in (("offer",2,self.old["offer"][2]+1),("events",2,0)):
            fields = self.row[name].copy()
            fields[i] = bad
            with self.subTest(name=name), self.assertRaises(ValueError):
                verify(self.row|{name:fields},self.old)


if __name__ == "__main__":
    unittest.main()
