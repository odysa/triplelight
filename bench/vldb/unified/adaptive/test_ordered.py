"""Independent raw-label checks of monotone intervals and accounting."""
from collections import Counter
from itertools import product
import unittest

import natural_check
import ordered_check


class Ordered(unittest.TestCase):
    def test_clipped_runs_with_projected_and_repeated_endpoints(self):
        ids=(0,7,(1<<64)-1)
        for mask in range(1,512):
            rows=[(s,o) for i,(s,o) in enumerate(product(ids,repeat=2)) if mask&(1<<i)]
            for target in (0,1):
                if len({e[target] for e in rows})<2:
                    continue
                physical=sorted(rows,key=lambda e:(e[1-target],e[target]))
                for axis in (None,0,2):
                    labels=ids if axis is not None else None
                    local=[(ids.index(s) if axis==0 else s,ids.index(o) if axis==2 else o) for s,o in rows]
                    profile=natural_check.profile(17,local,target)
                    for first in (0,2):
                        tested=Counter()
                        ordered_check.account(tested,profile,first)
                        clipped=ordered_check.clip(profile,local,axis,labels,(),None)
                        actual=Counter()
                        ordered_check.account(actual,profile,first,clipped)
                        self.assertEqual(actual,tested)
                        for key in ids:
                            for lower in (0,8,ids[-1]):
                                fixed=((first,key),)
                                selected=ordered_check.clip(profile,local,axis,labels,fixed,(2-first,lower))
                                bill=Counter()
                                ordered_check.account(bill,profile,first,selected)
                                hits=[i for i,edge in enumerate(physical)
                                      if edge[first//2]==key and edge[1-first//2]>=lower]
                                self.assertEqual([i for chain in selected[0] for _,i in chain],hits)
                                self.assertEqual(bill["chosen"],len(hits))
                                self.assertEqual(bill["slots"],len(rows))
                                self.assertEqual(bill["refills"]+bill["intervals"],len(hits))
                                if not hits:
                                    self.assertEqual((bill["cache_reads"],bill["cursor_bytes"]),(0,0))
                                if first!=2*target:
                                    self.assertEqual((bill["comparisons"],bill["updates"]),(0,0))

    def test_repeated_boundaries_and_rejected_owner_skip(self):
        class Descriptor:
            low=(0,17,0)
            high=(10,17,20)

        samples=[[5,17,0,12]]
        edges=[(0,0),(0,4),(1,4),(1,20)]
        profile=natural_check.profile(17,edges,1)
        forecast=ordered_check.Forecast(samples)
        forecast.capture([profile],Descriptor(),{17:edges},[0,10],0)
        report=forecast.payload()
        equal=report["full"][1]
        self.assertEqual((equal["runs"],equal["slots"],equal["intervals"]),(1,4,1))
        self.assertEqual((equal["updates"],equal["comparisons"]),(0,0))
        for rank,order in enumerate(ordered_check.ORDERS):
            for i,kind in enumerate(ordered_check.scale_panel.KINDS):
                data=report["peek"][5*rank+i]
                n={"pair":2,"seek":1}.get(kind,3)
                if 0 in order[:n]:
                    self.assertEqual(data["slots"],0)
                else:
                    self.assertEqual(data["slots"],4)


if __name__=="__main__":
    unittest.main()
