"""Independent count and cost checks for coalesced endpoint marginals."""
from pathlib import Path
import struct
import tempfile
import unittest

from degree_check import answers,Node,Tree,overlap,estimate
import degree_panel


class Degree(unittest.TestCase):
    def test_join_against_cartesian_product(self):
        last=(1<<64)-1
        rows=[(0,1,2),(0,1,last),(0,0,1),(1,0,0),(1,1,1),(last,0,1),(last,2,last)]
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"rows"
            path.write_bytes(b"".join(struct.pack("<3Q",*row) for row in sorted(rows)))
            samples=list(answers(path))
        self.assertEqual(len(samples),8)
        for i,q in enumerate(samples):
            a,b=2*(i&1),i&2
            left=[r[a] for r in rows if r[1]==0]
            right=[r[b] for r in rows if r[1]==i//4]
            self.assertEqual(q["joined"],sum(x==y for x in left for y in right))
            self.assertEqual(q["common"],len(set(left)&set(right)))
            self.assertEqual(q["keys"],len(set(left)|set(right)))
            self.assertEqual(q["rows"],[3,3])

    def test_closed_endpoint_overlap_and_extremes(self):
        last=(1<<64)-1
        leaves=[Node(2,(i,7,i),(i+1,7,i+1),100) for i in (0,1,2,last-1)]
        leaves.append(Node(1,(2,7,2),(2,7,2),50))
        self.assertEqual(overlap(leaves,[(7,0),(7,2)]),4)
        self.assertEqual(overlap(leaves,[(7,0),(1,0)]),2)
        self.assertEqual(overlap(leaves,[(8,0),(8,2)]),0)

    def test_opposite_legs_open_once_or_separate(self):
        leaves=[Node(4,(i,7,100+i),(i+3,7,103+i),64) for i in (0,4)]
        root=Node.page(leaves)
        legs=((7,0),(7,2))
        self.assertEqual(estimate(root,legs,"once")["bytes"],28+120+2*64)
        self.assertEqual(estimate(root,legs,"separate")["bytes"],28+2*(120+2*64))
        for mode in ("overlap","infer"):
            event=estimate(root,legs,mode)
            self.assertEqual(event["bytes"],28+120+4*64)
            self.assertEqual(event["separated"],2)

    def test_elide_matrices_only_with_exact_counts(self):
        group=(41,28,8)
        leaves=[Node(12,(i,7,1),(i+6,7,3),160,group=group,side=0,d=4) for i in (0,8)]
        root=Node.page(leaves)
        axes=((7,0),(7,2))
        exact=estimate(root,axes,"infer")
        self.assertEqual(exact["axis_pages"],1)
        self.assertEqual(exact["bytes"],28+120+28)
        self.assertEqual(exact["owner_rows"],48)
        self.assertEqual(estimate(root,[axes[1]]*2,"infer")["axis_pages"],0)
        leaves[0].rows=11
        less=estimate(root,axes,"infer")
        self.assertEqual(less["images"],160)
        self.assertEqual(less["owner_rows"],24)

    def test_coalescing_and_depth_at_the_partial_tree_boundary(self):
        tree=Tree()
        for i in range(65):
            tree.leaves.append(Node(2,(2*i,11,2*i),(2*i+1,11,2*i+1),40))
        plan,=tree.forecast([dict(predicates=[11,11],bits=1)],2)
        self.assertEqual(plan["depth"],[2,2,2])
        self.assertEqual(plan["bound"],10)
        billing=plan["by_mode"]
        self.assertEqual(billing["overlap"],billing["once"])
        self.assertEqual(billing["once"]["coalesced"],67)
        self.assertEqual(billing["once"]["seeks"],69)
        self.assertEqual(billing["separate"]["seeks"],137)

    def test_reject_wrong_answer_or_charge(self):
        sample=dict(predicates=[1,1],bits=3,rows=[7,7],joined=7,keys=7,common=7,hash=234)
        plan=dict(bound=2,heads=1,labels=0,by_mode=dict(infer=dict(seeks=2,bytes=100)))
        event=dict(**sample,sample=0,images=0,directory=100,bytes=100,reads=2,seeks=2,
                   axis_rejected=0,descriptor_rows=14,owner_rows=0,matrix_rows=0,
                   materialized=0,decoded=0,peak_pairs=2,peak_slots=2,peak_heads=1,peak_axis_bytes=0)
        degree_panel.check(event,0,sample,"infer",plan)
        for field in ("joined","hash","bytes","seeks","descriptor_rows","peak_pairs","peak_axis_bytes","peak_heads"):
            bad=event|{field:event[field]+1}
            with self.assertRaises(ValueError):
                degree_panel.check(bad,0,sample,"infer",plan)

    def test_all_registered_packets_and_counterexamples(self):
        root=Path(__file__).resolve().parent/"evidence"
        total=0
        for tag in ("toy","real","skew","cube","braid","thin","wide"):
            records=degree_panel.replay(root/f"degrees-{tag}-128-v36.jsonl")
            rows={(r["case"],r["layout"],r["task"]):r for r in records}
            total+=sum(r["queries"] for r in rows.values())
            if tag=="toy":
                once=rows["gap","auto","once"]
                split=rows["gap","auto","overlap"]
                self.assertGreaterEqual(once["peak_pairs"],65_537)
                self.assertLessEqual(split["peak_pairs"],256)
                self.assertGreater(split["bytes"],once["bytes"])
                self.assertEqual(rows["diagonal","auto","once"]["bytes"],
                                 rows["diagonal","auto","overlap"]["bytes"])
                self.assertEqual(rows["rectangle","strict","infer"]["leaves"],0)
            if tag=="real":
                for c in ("ontology","citations"):
                    base=rows[c,"auto","overlap"]
                    shared=rows[c,"pooled","infer"]
                    self.assertLess(shared["bytes"],base["bytes"])
                    self.assertGreater(shared["peak_queue_bytes"],base["peak_queue_bytes"])
                    self.assertLess(base["peak_pairs"],rows[c,"auto","once"]["peak_pairs"])
        self.assertEqual(total,960)


if __name__=="__main__":
    unittest.main()
