"""Run overlap, cache admission and placement controls."""
from collections import Counter
from itertools import permutations
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

import join_model
import transmit_check as model
import transmit_panel as panel


class TestTransfer(unittest.TestCase):
    def test_all_legal_interleavings_of_six_distinct_edges(self):
        # Every order with one contiguous list per owner. Each list may
        # itself have arbitrary permutations, beyond currently stored forms.
        edges=[(s,y) for s in range(2) for y in range(3)]
        seen=set()
        for order in permutations(edges):
            if len(model.stretches(order,0))>2:
                continue
            for linked in (False,True):
                part=SimpleNamespace(carrier=2,rows=order,n=6,ordinal=True,linked=linked,
                                     events=[y for _,y in order])
                part.literal_count=len(model.stretches(order,1)) if linked else part.n
                segment=model.Segment.of(part)
                seen.add(segment.minimum)
                for active in [(0,1),(2,1),(3,0),(1,5)]:
                    front=[{i:1 for i in range(3) if mask>>i&1} for mask in active]
                    bill=Counter()
                    segment.add(front,active,bill)
                    contacts=sum(x in front[0] for x,y in edges)+sum(y in front[1] for x,y in edges)
                    self.assertEqual(contacts,bill["contacts"])
                    self.assertLessEqual(bill["emitted"],contacts)
                    raw,grouped,_,funded=[model.costs(bill,arm,contacts) for arm in model.ARMS[1:]]
                    self.assertEqual(raw["probes"],12)
                    self.assertLessEqual(grouped["probes"],12)
                    self.assertLessEqual(funded["table_reads"]+funded["table_writes"],16*funded["hits"])
        self.assertEqual(seen,{5,6})

    def test_admission_with_wide_shifted_masks(self):
        limit=(1<<64)-1
        for mask in (0,limit):
            self.assertIsNone(model.offer(mask,2,128))
        for offset in range(64):
            for high in range(offset,64):
                mask=(2<<high)-(1<<offset)
                if mask==limit:
                    continue
                for classes in (2,7,31,160,256):
                    width,paid=model.offer(mask,classes,192)
                    self.assertLess(mask>>offset,256**width-1)
                    self.assertGreaterEqual(mask>>offset,256**(width-1)-1)
                    if paid:
                        for actual in (192,224,256):
                            for keys in (1,classes):
                                self.assertLessEqual(width*(actual+classes+keys)+16*keys,16*actual)
        self.assertIsNone(model.offer(1,257,256))

    def test_reversed_control_and_degree_skew(self):
        clouds={}
        for case in panel.CONTROLS:
            with tempfile.TemporaryDirectory() as folder:
                path,data=panel.Trial.fixture(case,None,Path(folder))
                edges=list(join_model.triples(path))
                self.assertEqual(len(edges),data["rows"])
                self.assertEqual(edges,sorted(set(edges)))
                clouds[case]=edges
        self.assertEqual(sorted((o,p,s) for s,p,o in clouds["aliases"]),clouds["flipped"])
        self.assertEqual(len({o for _,_,o in clouds["scarce"]}),225*32)


if __name__=="__main__":
    unittest.main()
