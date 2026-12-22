"""Admission, accounting and stable controls for the monotone frontier."""

import copy
import unittest

from monotone_check import audit, charge, verify


class Monotone(unittest.TestCase):
    def test_external_worst_cases_and_small_widths(self):
        for n, ops in ((100_000_000,600_065_536),(1_253_567_798,7_521_472_324)):
            args = n,n,1 << 32,8604,92_498_623,131072
            self.assertEqual(charge(*args,False)[0],ops)
        case = 20_134_879,20_134_879,1 << 32,8604,92_498_623,131072
        self.assertEqual(charge(*case,True)[0],106_560_628)
        self.assertEqual(charge(1,1,1,1,1,0,True),(65576,0,0,40))

    def test_owner_reservations_and_queue_receipt_agree(self):
        head, descriptions, visits = audit("ontology")
        desc = descriptions[0]
        stop = desc["edges"]
        trial = visits["stream",0,stop][8192]
        for field in (0,1,2,3,4,5,6,7,8,9,10,11):
            bad = copy.deepcopy(trial)
            bad["receipt"][field] = 1 << 42
            with self.subTest(field=field), self.assertRaises(ValueError):
                verify(bad,head,desc,stop,8192)

    def test_tied_label_needs_no_tie_array(self):
        _, desc, visits = audit("tie")
        row = visits["flat",1,desc[1]["edges"]][0]
        self.assertEqual(row["receipt"][4],0)
        self.assertEqual(row["receipt"][9],0)
        self.assertEqual(row["decoded"],300000)

    def test_first_row_may_require_the_whole_owner_pass(self):
        _, desc, visits = audit("ladder")
        early = visits["stream",0,1][8192]
        full = visits["stream",0,desc[0]["edges"]][8192]
        self.assertEqual(early["receipt"][3:5],full["receipt"][3:5])
        self.assertGreater(early["buffered"],desc[0]["groups"])
        self.assertEqual(early["receipt"][10],0)


if __name__ == "__main__":
    unittest.main()
