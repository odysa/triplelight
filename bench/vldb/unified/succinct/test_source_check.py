"""Predicate-address scratch pricing and independently measured PS construction."""

import copy
import unittest

from source_check import STREAM, a96, audit, ceiling, prior, verify


class Source(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ontology = audit("ontology")

    def test_recover_the_same_trial_rows_without_direct_lookups(self):
        head,queries,visits = self.ontology
        desc = queries[0]
        key = "stream",0,desc["edges"]
        stream = visits["stream"][key][a96.CAP]
        self.assertGreater(stream["source"][3],desc["groups"])
        self.assertGreater(stream["source"][2],0)
        self.assertLess(stream["reads"],visits["direct"][key][a96.CAP]["reads"])
        head = head | dict(env=prior.OPTIONS | STREAM)
        for index in range(4):
            bad = copy.deepcopy(stream)
            bad["source"][index] = 1 << 60
            with self.subTest(field=index), self.assertRaises(ValueError):
                verify(bad,head,desc,desc["edges"],a96.CAP)

    def test_one_predicate_needs_no_routing_queue(self):
        _,queries,visits = audit("tie")
        for stop in queries[0]["stops"]:
            report = visits["stream"]["flat",0,stop][a96.CAP]
            self.assertEqual(report["source"],[0]*4)
        self.assertEqual(ceiling(300000,300000,0),0)

    def test_query_grant_uses_disjoint_phases(self):
        _,queries,visits = self.ontology
        for stop in queries[0]["stops"]:
            row = visits["stream"]["flat",0,stop][a96.CAP]
            _,bound,peak,_ = row["source"]
            _,groups,price,stage,live,_,actual,*_ = row["receipt"]
            self.assertLessEqual(4*groups+peak,stage)
            self.assertEqual(stage,max(live,4*groups+bound))
            self.assertLessEqual(max(stage,live+actual)+a96.RESERVE,price)


if __name__ == "__main__":
    unittest.main()
