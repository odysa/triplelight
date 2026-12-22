"""Independent controls for construction classes, pressure and sorted input."""
from pathlib import Path
import tempfile
import unittest

import assemble_panel as panel


class Assembly(unittest.TestCase):
    def test_exact_width_boundaries_and_mixed_columns(self):
        profile=[(2,2,2,2,1,b) for b in (0,16,17,32,33,64,65,96)]
        narrow=panel.expected(profile,"Fit")
        self.assertEqual(narrow["slot_rows"],[4,4,4,4])
        self.assertEqual(narrow["slot_bytes"],88)
        self.assertEqual(narrow["scratch_peak"],96)
        self.assertEqual(panel.expected(profile,"Wide")["slot_rows"],[0,0,12,4])
        self.assertEqual(panel.expected(profile,"Ordinal")["slot_rows"],[0,0,0,16])

    def test_later_directory_can_define_the_peak(self):
        profile=[(1,1,1,1,1,0),(257,257,1,257,257,9)]
        cost=panel.expected(profile,"Fit")
        self.assertEqual(cost["seen_bytes"],48)
        self.assertEqual(cost["scratch_peak"],514+40)

    def test_source_rank_and_uint64_extremes(self):
        with tempfile.TemporaryDirectory() as d:
            path,data=panel.fixture("boundary",None,Path(d),None)
            rows=list(panel.join_model.triples(path))
            self.assertEqual(rows[-1],(511,6,panel.MASK))
            self.assertEqual(rows,sorted(set(rows)))
            self.assertEqual(len(rows),data["rows"])

    def test_verified_construction_across_inputs_and_layouts(self):
        import axis_panel
        evidence=Path(__file__).resolve().parent/"evidence"
        cases=dict(anchors=panel.CASES,bands=("ontology","citations","shared","disjoint","ragged"),
                   one=("citations","dense","shared","ragged","overflow"),
                   wide=("citations","dense","shared","ragged","overflow"))
        images=paired=workers=0
        seen=set()
        for layout,names in cases.items():
            for name in names:
                path=evidence/f"assemble-{name}-{layout}-v56.jsonl.gz"
                head,*runs,end=axis_panel.records(path)
                self.assertEqual((head["revision"],head["binary"],head["case"],head["layout"]),
                                  ("eff3cbdcd63f005b35632aa37eb4bfaeec60b81e","4b2d5e0384852c8e80881683152176d73583783927eede5ce29cbfb137c1432b",name,layout))
                workers+=len(runs)
                images+=1
                results={r["plan"]:r for r in panel.replay(path)}
                self.assertEqual(set(results),set(panel.PLANS))
                fit=results["Fit"]
                seen.update(i for i,n in enumerate(fit["slot_rows"]) if n)
                if name in panel.scans.CASES:
                    old=evidence/f"sweep-{name}-{layout}-v55.jsonl.gz"
                    header,image,*_=axis_panel.records(old)
                    self.assertEqual(header["data"],head["data"])
                    self.assertEqual(image["sha256"],end["image"])
                    paired+=1
                if name=="boundary":
                    self.assertEqual(fit["slot_rows"],[512,1024,1024,1024])
                if name=="span":
                    self.assertEqual(fit["slot_rows"],[0,0,0,262144])
        self.assertEqual((images,paired,workers),(29,24,232))
        self.assertEqual(seen,set(range(4)))


if __name__=="__main__":
    unittest.main()
