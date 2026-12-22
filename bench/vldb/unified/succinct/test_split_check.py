"""Independent pricing, corrupted admission records and observed direct lookup cost."""

import copy
from hashlib import sha256
import json
import unittest

from split_check import ARCHIVE, CAP, DIRECT, SPLIT, audit, charge, prior, queue_limit, verify


class Split(unittest.TestCase):
    def test_billion_admission_cut_and_no_resident_upper_bound(self):
        n = 1_253_567_798
        def ops(groups,direct):
            return charge(n,groups,n,8604,92_498_623,False,True,direct)[0]
        self.assertEqual(ops(266_610_922,False),1792 << 20)
        self.assertEqual(ops(266_610_923,False),(1792 << 20)+4)
        self.assertEqual(ops(n,False),7_521_472_324)
        self.assertEqual(ops(n,True),1_210_349_568)
        self.assertEqual(charge(100_000_000,100_000_000,100_000_000,8604,92_498_623,
                                False,True,True)[0],95_774_320)

    def test_exact_two_stream_rounding_plus_all_pending_lists(self):
        def size(g,k):
            if k == 0:
                return 0
            shift = max(1,g//k).bit_length()-1
            return 8*((k+((g-1)>>shift)+63)//64 + (k*shift+63)//64)
        n = 181
        for m in (1,3,63,64,65,181):
            pending = [0]*(n+1)
            for depth in range(1,8):
                upper = queue_limit(n,m,depth,True)
                self.assertLessEqual(upper,queue_limit(n,m,depth,False))
                for mass in range(1,n+1):
                    # This and the independent Rust unit both charge an
                    # arbitrary partition of the child mass. At depth d,
                    # only d-1 pending siblings can precede a binary split.
                    children = max(size(m, left) + size(m, mass - left) for left in range(mass + 1))
                    self.assertLessEqual(pending[n-mass]+size(m,mass)+children,upper)
                pending = [max(pending[k-j]+size(m,j) for j in range(k+1)) for k in range(n+1)]

    def test_no_owner_table_charges_lookups_on_an_ordinary_posting(self):
        head,requests,cases = audit("ontology")
        desc = requests[0]
        key = ("stream",0,desc["edges"])
        row = cases["joint"][key][CAP]
        self.assertEqual(row["owner"][0],desc["edges"])
        self.assertGreater(row["owner"][1],0)
        self.assertGreater(row["reads"],cases["a93"][key][CAP]["reads"])
        head = head | dict(env=prior.OPTIONS | SPLIT | DIRECT)
        for array,field in (("owner",0),("owner",1),("receipt",2),("receipt",3),("receipt",7)):
            bad = copy.deepcopy(row)
            bad[array][field] = 1 << 60
            with self.subTest(array=array,field=field), self.assertRaises(ValueError):
                verify(bad,head,desc,desc["edges"],CAP)

    def test_oversized_stream_refusal_archived(self):
        record = json.loads((ARCHIVE/"oversized.json").read_text())
        text = "".join(record["lines"])
        self.assertEqual(sha256(text.encode()).hexdigest(),record["sha256"])
        self.assertIn("invalid succinct index",text)
        self.assertIn("7 passed; 1 failed",text)


if __name__ == "__main__":
    unittest.main()
