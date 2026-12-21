"""Replay independent endpoint counts and separate duplicate reads from axis pruning."""
import json
from pathlib import Path
import unittest

import join_panel

ROOT = Path(__file__).resolve().parent / "evidence"


class Join(unittest.TestCase):
    def test_self_witness_and_saved_leaf_bound(self):
        path = ROOT / "isolate-v19.jsonl"
        records = list(join_panel.replay(path))
        self.assertEqual(sum(r["samples"] for r in records),118)
        for forest,separate in zip(records[::2],records[1::2],strict=True):
            for key in ("case","samples","nonempty","rows","witnesses","seeks","bytes","decoded","deferred"):
                self.assertEqual(forest[key],separate[key])
            self.assertLessEqual(separate["max_retained"],forest["max_retained"])
            self.assertLessEqual(separate["projected"],forest["projected"])
            if forest["case"]=="star":
                self.assertEqual(forest["max_retained"],278528)
                self.assertEqual(separate["max_retained"],0)
                self.assertEqual(separate["witnesses"],393216)
                self.assertEqual(separate["self_hits"],327680)
            if forest["case"]=="citations":
                self.assertEqual(separate["max_retained"],forest["max_retained"])

    def test_deferred_cover_and_compressed_middle(self):
        path = ROOT / "forest-v18.jsonl"
        records = list(join_panel.replay(path))
        self.assertEqual(len(records),10)
        self.assertEqual(sum(r["samples"] for r in records),108)
        for repeated,forest in zip(records[::2],records[1::2],strict=True):
            for key in ("case","samples","nonempty","rows","witnesses"):
                self.assertEqual(repeated[key],forest[key])
            self.assertLessEqual(forest["bytes"],forest["union"])
            self.assertLessEqual(forest["union"],repeated["bytes"])
            self.assertLess(forest["decoded"],repeated["decoded"])
            if repeated["case"]=="citations":
                self.assertEqual((forest["nonempty"],forest["rows"],forest["witnesses"]),(10,418,3453))
                self.assertEqual((repeated["bytes"],forest["union"],forest["bytes"]),
                                 (23704576,5597144,2926264))
            if repeated["case"]=="ontology":
                self.assertEqual(forest["witnesses"],0)
            if repeated["case"]=="complete":
                self.assertEqual(forest["bytes"],forest["union"])
        for row in map(json.loads,path.read_text().splitlines()):
            if row.get("task")=="join_forest":
                for e in row["events"]:
                    self.assertLessEqual(e["reused"],e["saved_leaves"])
                    self.assertLessEqual(e["saved_leaves"],e["anchor_leaves"])
                    self.assertLessEqual(e["saved_bytes"],e["images"])


if __name__ == "__main__":
    unittest.main()
