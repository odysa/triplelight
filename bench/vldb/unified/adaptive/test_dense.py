"""Check dense probes, sparse fallback and stationary image identity."""
from collections import Counter
from pathlib import Path
import tempfile
import unittest

import dense_check as model
import sweep_panel


class Dense(unittest.TestCase):
    def test_exhaustive_small_domains_and_virtual_terminal(self):
        for height in range(1,11):
            for mask in range(1,1<<height):
                rows=[x for x in range(height) if mask&(1<<x)]
                calls,reads=model.probes(height,rows)
                runs=sum(not mask&(1<<x) and (x==0 or mask&(1<<(x-1))!=0) for x in range(height))
                self.assertEqual(calls,runs)
                self.assertLessEqual(reads,runs*len(rows).bit_length())

    def test_decision_is_strict(self):
        for missing,expected in [(0,0),(15,113),(16,0),(17,0)]:
            rows=list(range(missing,128))
            full,search=model.columns(128,{1:rows})
            self.assertEqual(search["search_entries"],expected)
            self.assertEqual(full["full_entries"],0 if missing else 128)

    def test_sparse_and_dense_partitions(self):
        expected=Counter()
        for name in ("pinhole","edges","striped","break","streak","rescue"):
            with tempfile.TemporaryDirectory() as tmp:
                path,meta=model.fixture(name,None,Path(tmp),None)
                self.assertEqual(path.stat().st_size,24*meta["rows"])
                self.assertEqual(len(sweep_panel.packet(path,meta["rows"])),58)
                expected[name]=meta["rows"]
        self.assertEqual(expected,dict(pinhole=199945,edges=199679,striped=112578,
                                      streak=187434,rescue=491520,**{"break":57825}))

    def test_cost_control(self):
        full=[(x,y) for x in range(256) for y in range(7)]
        rows,columns=model.census(full,256,10,8,sweep_panel.BYTES)
        self.assertEqual(rows["Combined"]["links"],1792)
        self.assertEqual(rows["Combined"]["traffic"],4*(2*1792+256)+8*28+80*1792)
        for plan in ("Rectangles","Missing","Search"):
            self.assertEqual(rows[plan]["links"],0)
            self.assertEqual(rows[plan]["traffic"],0)
            self.assertEqual(columns[plan]["full_entries"],len(full))
            self.assertEqual(columns[plan]["traffic"],0)


if __name__=="__main__":
    unittest.main()
