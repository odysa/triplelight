"""Reject a scalar receipt that gives credit twice or includes planning work."""

import unittest

from observed_check import OUT, audit, paired


class Observed(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _,old,current,_=audit("citations",OUT)
        key="pso",None,352807,"seeded","refund"
        cls.old=old["compose"][key]
        cls.current=current["compose"][key]

    def test_direct_top_up_is_used_on_projected_rows(self):
        self.assertGreater(self.current["read_floor"],self.old["read_floor"])
        self.assertGreater(self.current["consumed"],0)
        self.assertLess(self.current["consumed"],self.current["retained"])

    def test_loaded_items_redeem_only_the_old_scalar_floor(self):
        changed=dict(self.current,recovered=self.current["recovered"]+8)
        with self.assertRaises(ValueError):
            paired(changed,self.old)

    def test_direct_walk_cannot_buy_credit_with_planning_or_loading(self):
        changed=dict(self.current)
        available=changed["read_bytes"]-changed["source_bytes"]-changed["plan_reads"]-changed["load_reads"]
        changed["read_floor"]=available+changed["recovered"]+8
        with self.assertRaises(ValueError):
            paired(changed,self.old)

    def test_off_and_fixed_prepaid_rows_must_be_identical(self):
        row=dict(window="prepaid",read_bytes=17)
        with self.assertRaises(ValueError):
            paired(dict(row,read_bytes=16),row)


if __name__=="__main__":
    unittest.main()
