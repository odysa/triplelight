"""Negative controls for the price and delivery proofs of an interval inverse."""
import unittest

from remaining_check import OUT, audit, verify


class Interval(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        prior,rows = audit("ontology",OUT)["off"]
        key = ("compose","pso",1152921504606885069,512,"refund")
        cls.old,cls.row = prior[key]["match"],rows[key]["match"]

    def test_cost_certificate_and_position_charge(self):
        self.assertEqual(self.row["range"][0],1)
        self.assertLess(self.row["reads"],self.old["reads"])
        for index,bad in [(0,0),(3,0),(4,1),(5,1<<31),(6,0),(7,0),(8,0)]:
            span = self.row["range"].copy()
            span[index] = bad
            with self.subTest(index=index),self.assertRaises(ValueError):
                verify(self.row|{"range":span},self.old,True)
        with self.assertRaises(ValueError):
            verify(self.row|{"sorted":0},self.old,True)

    def test_scope_and_baseline_must_match(self):
        with self.assertRaises(ValueError):
            verify(self.row,self.old,False)
        with self.assertRaises(ValueError):
            verify(self.row,self.old|{"reads":self.old["reads"]+8},True)


if __name__ == "__main__":
    unittest.main()
