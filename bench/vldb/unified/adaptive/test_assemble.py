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


if __name__=="__main__":
    unittest.main()
