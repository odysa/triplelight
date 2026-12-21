"""Adversarial paired degree requests and independent merge certificates."""
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import degree_panel
import natural_check
import page_check


class Natural(unittest.TestCase):
    def test_static_order_predicts_tournament_comparisons(self):
        for n in range(1,7):
            for values in product(range(3),repeat=n):
                groups=[]
                for i,x in enumerate(values):
                    if not i or x<values[i-1]:
                        groups.append([])
                    groups[-1].append(x)
                r=len(groups)
                # Recompute every ancestor of each retired occurrence.
                leaves=[None]*r+[list(row) for row in groups]
                tree=[None]*(2*r)
                matches=duels=0
                def duel(j):
                    nonlocal matches,duels
                    matches+=1
                    left,right=tree[2*j:2*j+2]
                    if None in (left,right):
                        tree[j]=right if left is None else left
                    else:
                        duels+=1
                        tree[j]=min(left,right,key=lambda k:(leaves[k][0],k))
                for j in range(r,2*r):
                    tree[j]=j
                for j in range(r-1,0,-1):
                    duel(j)
                while tree[1] is not None:
                    k=tree[1]
                    leaves[k].pop(0)
                    if not leaves[k]:
                        tree[k]=None
                    k//=2
                    while k:
                        duel(k)
                        k//=2
                self.assertEqual(natural_check.tournament(groups),(matches,duels))

    def test_equal_degrees_different_number_of_descents(self):
        with TemporaryDirectory() as d:
            for name in degree_panel.RUNS:
                raw=Path(d)/name
                degree_panel.fixture(raw,name)
                with raw.open("rb") as stream:
                    rows=list(page_check.TRIPLE.iter_unpack(stream.read(128*24)))
                profile=natural_check.profile(13,[(s,o) for s,_,o in rows],1)
                self.assertEqual((profile.lists,profile.keys,profile.n),(64,128,128))
                self.assertEqual(profile.runs,int(name[4:]))
                for requests in [set(),{(13,0)},{(13,2)},{(13,0),(13,2)}]:
                    bill=natural_check.bill()
                    profile.add(requests,bill)
                    self.assertEqual(bill["peer_rows"],128*int((13,0) in requests))
                    self.assertEqual(bill["target_rows"],128*int((13,2) in requests))
                    self.assertEqual(bill["refills"]+bill["active_runs"],bill["target_rows"])


if __name__=="__main__":
    unittest.main()
