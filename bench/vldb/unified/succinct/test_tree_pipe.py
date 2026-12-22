"""Dense support, sterile probes and signed losses under a page interruption."""

import copy
import unittest

from tree_pipe import audit, check


class Tree(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.alternating = audit("alternating")
        cls.wide = audit("wide")

    def test_a_dormant_offer_can_increase_first_page_reads(self):
        rows = self.alternating["flat"][3]["plain",0,16]
        trial = rows["tree"]
        paid = rows["paid"]
        receipt = trial["receipt"]
        self.assertGreater(receipt[4],0)
        self.assertEqual(receipt[6],0)
        self.assertEqual(trial["reads"],paid["reads"]+receipt[4])
        self.assertEqual(trial["reads"],34808)

    def test_extra_charge_and_scalar_payment_are_independently_verified(self):
        rows = self.wide["stream"][3]["plain",0,7438]
        bill = rows["tree"]["receipt"]
        self.assertEqual(bill[4]+bill[7],bill[5])
        self.assertTrue(0 < bill[8] < bill[2] < bill[9])
        self.assertLess(rows["tree"]["reads"],rows["paid"]["reads"])
        self.assertGreater(rows["tree"]["reads"],rows["pull"]["reads"])
        for field in range(10):
            bad = copy.deepcopy(rows["tree"])
            bad["receipt"][field] = 1 << 62
            with self.subTest(field=field), self.assertRaises(ValueError):
                check(bad,rows["off"],eligible=True,n=7438,stop=7438)

    def test_exact_contiguous_halves_cannot_finance_projection(self):
        for graph in ("left","right"):
            for _,_,_,visits in audit(graph).values():
                for rows in visits.values():
                    for method in ("tree","tree-quarter"):
                        self.assertEqual(rows[method]["reads"],rows["off"]["reads"])
                        self.assertEqual(rows[method]["receipt"][4:10],[0]*6)

    def test_stop_precedes_probe(self):
        for _,_,_,visits in self.alternating.values():
            row = visits["plain",0,1]
            self.assertEqual(row["tree"]["receipt"][2],1)
            self.assertEqual(row["tree"]["reads"],row["off"]["reads"])
            self.assertEqual(row["tree"]["receipt"][4:10],[0]*6)


if __name__ == "__main__":
    unittest.main()
