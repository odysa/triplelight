"""Mutations of the in-memory aggregates. No private files or engine needed."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import verify


class Audit(unittest.TestCase):
    def setUp(self):
        self.original = (HERE/"aggregates.json").read_bytes()
        self.data = verify.load(self.original)

    def reject(self, *changes):
        row = deepcopy(self.data)
        for path, value in changes:
            dest = row
            for key in path[:-1]:
                dest = dest[key]
            dest[path[-1]] = value
        with self.assertRaises(ValueError):
            verify.check(row)

    def test_report(self):
        self.assertEqual(verify.report(self.original).encode(), (HERE/"RESULTS.md").read_bytes())

    def test_schema(self):
        with self.assertRaises(ValueError):
            verify.load(b'{"field":1,"field":2}')
        self.reject((("unexpected",), 1))
        self.reject((("screen","unexpected"), 1))
        self.reject((("acquisition","io_stat_available"), False))
        self.reject((("screen","predicates"), "unsupported"))
        self.reject((("graph","retained"), 8604.0))

    def test_preserve_failures(self):
        self.reject((("acquisition","attempt_rc",0), 0))
        self.reject((("acquisition","measured_children",0), 1))
        self.reject((("acquisition","io_stat_available"), 1))
        self.reject((("controls","local",2,4), 0))
        self.reject((("synthetic","refused",4), 0))

    def test_receipts(self):
        self.reject((("acquisition","build","trace_ns",3), 0))
        self.reject((("acquisition","build","wall_ns"), 1000000000))
        self.reject((("acquisition","query","log_bytes"), 0))
        self.reject((("acquisition","query","current_max"), 12*2**30))
        self.reject((("acquisition","snapshots",1,"peak"), 1197060*1024))
        self.reject((("acquisition","snapshots",2,"events",2), 2))
        self.reject((("acquisition","snapshots",3,"events",4), 1))
        self.reject((("acquisition","snapshots",1,"swap"), 1))

    def test_scope_and_synthetic(self):
        self.reject((("screen","families",1,1), 0))
        self.reject((("screen","checks"), [32,0]))
        self.reject((("screen","reference_sources",5), 0))
        self.reject((("synthetic","projections"), 55))
        self.reject((("synthetic","projection_checks"), 9937))
        self.reject((("synthetic","by_mask",0,4), 10000))
        self.reject((("synthetic","events"), 138))

    def test_scans_and_bytes(self):
        self.reject((("graph","scanned_osp"), 0))
        self.reject((("graph","other"), 1))
        self.reject((("graph","matrix_bytes"), 1))
        self.reject((("graph","file_bytes"), 0))
        self.reject((("exploration","subsets",63,1), 48327), (("layers",6,"records"), 48327))

    def test_replay(self):
        self.reject((("layers",4,"narrowed"), 1))
        self.reject((("layers",5,"whole",1), 26))
        self.reject((("layers",0,"whole",2), 1))
        self.reject((("layers",6,"hist",2,0), 1), (("layers",6,"hist",2,2), 199))
        self.reject((("ablation","packed","width"), 1))
        self.reject((("ablation","after_sum","narrowed"), 0))
        self.reject((("exploration","subsets",48,3), 54))
        self.reject((("exploration","subsets",55,8), 1))
        self.reject((("exploration","edges"), 191))
        self.reject((("exploration","subsets",35,3), 45))


if __name__ == "__main__":
    unittest.main()
