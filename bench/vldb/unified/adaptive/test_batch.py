"""Recheck each batched request and its shared physical cover."""
from pathlib import Path
import unittest

import batch_panel

ROOT = Path(__file__).resolve().parent / "evidence"


class Batch(unittest.TestCase):
    def test_joint_covers_and_cross_query_witnesses(self):
        records = list(batch_panel.replay(ROOT / "shared-v20.jsonl"))
        self.assertEqual(len(records),18)
        self.assertEqual(sum(r["queries"] for r in records),354)
        for single,pages,stars in zip(records[::3],records[1::3],records[2::3],strict=True):
            self.assertEqual(single["witnesses"],pages["witnesses"])
            self.assertEqual(single["witnesses"],stars["witnesses"])
            self.assertEqual(pages["bytes"],stars["bytes"])
            self.assertLessEqual(pages["bytes"],single["bytes"])
            self.assertLessEqual(stars["saved_bytes"],pages["saved_bytes"])
            if stars["case"]=="fan":
                self.assertEqual((single["bytes"],stars["bytes"]),(1718956,41728))
                self.assertEqual(stars["projected"],2816)
                self.assertEqual(stars["witnesses"],241292)
            if stars["case"]=="complete":
                self.assertEqual(stars["cross_hits"],1024)
            if stars["case"]=="citations":
                self.assertEqual(stars["cross_hits"],0)


if __name__ == "__main__":
    unittest.main()
