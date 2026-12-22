"""Exhaustive independence checks on the Boolean star oracle."""
from collections import Counter
from itertools import product
from pathlib import Path
import tempfile
import unittest

import certify_check
import partition_check as model
import partition_panel as panel
import reach_oracle


class TestPartition(unittest.TestCase):
    def test_support_collapse_and_all_star_subsets(self):
        for masks in product(range(16),repeat=3):
            freq=Counter(x for x in masks if x)
            classes=tuple(sorted(freq))
            columns={tuple(x for x in classes if x>>j&1) for j in range(4)}-{()}
            choices=[]
            for bits in range(1<<len(classes)):
                rows={x for i,x in enumerate(classes) if bits>>i&1}
                remaining={s for s in columns if any(x not in rows for x in s)}
                deposits=sum(n*(1 if x in rows else sum(x in s for s in remaining)) for x,n in freq.items())
                choices.append((len(rows)+len(remaining),deposits,rows,remaining))
            optimum=min(x[0] for x in choices)
            tight=[item for item in choices if item[0]==optimum]
            n,rows,forced,_=model.stars(classes)
            self.assertEqual(n,len(columns))
            self.assertEqual(rows,set().union(*(x[2] for x in tight)))
            self.assertEqual(forced,set.intersection(*(x[3] for x in tight)))
            common=Counter()
            bills={m:Counter() for m in model.POLICIES}
            model.price(freq,17,common,bills)
            self.assertEqual((bills["cover"]["tests"],bills["cover"]["deposits"]),
                             (17*optimum,min(x[1] for x in tight)))

    def test_unchanged_sampler_needs_a_strictly_mixed_product(self):
        with tempfile.TemporaryDirectory() as d:
            path,data=panel.Trial.fixture("hybrid",None,Path(d))
            trial=reach_oracle.oracle(path,"hybrid")
            self.assertEqual(data["rows"],1024)
            rounds,_,_=certify_check.schedule(trial)
            requests=rounds[1][1][0]
            self.assertEqual([requests[100+i] for i in range(5)],[1,2,3,20,24])
            c,rows,forced,_=model.stars((1,2,3,20,24))
            self.assertEqual((c,rows,forced),(5,{20,24},{(1,3),(2,3)}))

    def test_high_lanes_and_large_equivalence_classes(self):
        huge=(1<<64)-1
        self.assertEqual(model.stars((huge,))[:3],(1,{huge},set()))
        self.assertEqual(model.stars(tuple(1<<i for i in range(64)))[0],64)
        self.assertEqual(model.stars((1,1<<63,huge))[0],3)


if __name__=="__main__":
    unittest.main()
