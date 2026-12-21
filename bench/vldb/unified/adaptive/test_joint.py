"""Check changed authority, padding and byte charges on small witnesses."""
from collections import Counter
import unittest
from types import SimpleNamespace

import axis_check
import joint_check
import position_check


class Joint(unittest.TestCase):
    def test_naive_page_can_make_file_larger(self):
        rows=[(i*65537,1,i*73%128) for i in range(128)]
        base,carrier,fields,plans=joint_check.offers(rows,position_check.costs)
        self.assertEqual((base,carrier,plans[0][2]),(394,0,None))
        lo,hi,d,net=fields[0]
        price=axis_check.cost(d,hi-lo+1-d)
        gap=len(axis_check.words(plans[0][0]))-13
        self.assertEqual((gap,price,net),(368,300,262))
        self.assertGreater(gap-price,0)
        self.assertLess(net-price,0)
        self.assertEqual(axis_check.savings([fields],1),0)

    def test_packed_projection_can_beat_byte_planes(self):
        rows=[(i,1,(i*73%19)*65537) for i in range(97)]
        base,carrier,fields,plans=joint_check.offers(rows,position_check.costs)
        self.assertEqual((base,carrier,plans[2][2]),(147,None,1))
        gap=len(axis_check.words(plans[2][0]))-13
        self.assertEqual((gap,fields[2][-1]),(56,57))

    def test_switch_owner_and_preserve_rank_pairs(self):
        for width,d in [(17,19),(97,19)]:
            rows=[(i*65537,1,i*73%d) for i in range(width)]
            _,carrier,fields,plans=joint_check.offers(rows,position_check.costs)
            ids,local,new=plans[0]
            self.assertEqual((carrier,new),(0,1))
            self.assertEqual([(ids[x],p,o) for x,p,o in local],rows)
            self.assertLess(fields[0][-1],len(axis_check.words(ids))-13)

    def test_wrong_membership_or_charge_rejected(self):
        import struct
        rows=[(i*65537,1,i*73%128) for i in range(128)]
        price,_,fields,plans=joint_check.offers(rows,position_check.costs)
        framing=struct.pack("<8sIQ",b"TLTILE01",1,128)+bytes(12)
        body=framing+bytes(price+1)
        entry=SimpleNamespace(low=(0,1,0),high=(127*65537,1,127))
        ids=plans[0][0]
        for changed,values in [(body,ids),(body[:-fields[0][-1]],ids[::-1])]:
            ref=joint_check.Reference([body],False,Counter())
            with self.assertRaises(ValueError):
                ref.recover(changed,entry,values,0,rows,position_check.costs)

    def test_registered_controls_and_order_work(self):
        from pathlib import Path
        import axis_panel
        import degree_panel
        root=Path(__file__).resolve().parent/"evidence"
        trials={}
        for path in sorted(root.glob("joint-*-v40.jsonl")):
            if "degrees" in path.name:
                continue
            for row in axis_panel.replay(path):
                key=(row["case"],row["k"],row["layout"])
                self.assertNotIn(key,trials)
                trials[key]=row
        self.assertEqual(len(trials),96)
        for case,k in {(case,k) for case,k,_ in trials}:
            ref=trials[case,k,"occurrences"]
            trial=trials[case,k,"occurstrict"]
            self.assertLessEqual(trial["bytes"],ref["bytes"])
            self.assertEqual(trial["queued"],ref["queued"])
            self.assertEqual(trial["generated_slots"],ref["generated_slots"]+
                             trial["activated"]-trial["retired"])
        self.assertEqual(trials["citations",128,"occurstrict"]["rotated"],115200)
        self.assertEqual(trials["skew",256,"occurstrict"]["bytes"],2_937_008)
        self.assertEqual(trials["wide",256,"occurpriced"]["groups"],0)
        self.assertLess(trials["wide",256,"fixstrict"]["bytes"],trials["wide",256,"occurpriced"]["bytes"])
        answers=0
        for path in sorted(root.glob("joint-degrees-*-v40.jsonl")):
            for row in degree_panel.replay(path):
                if row["task"]!="rows":
                    self.assertEqual(row["decoded"],0)
                answers+=row["queries"]
        self.assertEqual(answers,1440)


if __name__=="__main__":
    unittest.main()
