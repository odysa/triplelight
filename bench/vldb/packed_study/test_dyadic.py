"""Cross-check page placement without assuming contiguous grants always prevent splitting."""
from collections import Counter
import gzip
from hashlib import sha256
import json
import unittest

from check_dyadic import check, clock
from check_output import RESULTS
from dyadic_model import Aligned, adversaries
from dyadic_trial import TIMED, panels
from issue_clocks import clocks
from output_trial import EXTENTS


class Dyadic(unittest.TestCase):
    def test_order_counterbalanced_in_every_position(self):
        trials = dict(panels())
        del trials["controls"]
        for i in range(len(TIMED)):
            self.assertEqual(Counter(m[i] for m in trials.values()), Counter(dict.fromkeys(TIMED, 2)))

    def test_aligned_placement_consumes_one_page_without_reserving_neighbors(self):
        for mode in EXTENTS:
            writer = Aligned(mode)
            first, second = [], []
            writer.grow(first, 0, 7)
            writer.grow(second, 0, 7)
            writer.grow(first, 7, 513)
            self.assertEqual(first + second, {"dyadic": [0, 1, 8],
                                              "first": [0, 2, 1],
                                              "deferred": [0, 8, 1]}[mode])
            writer.release(second)
            writer.release(first)
            self.assertEqual(writer.copies()["total"], 520)

    def test_invalid_clock_order_and_duplicated_timer(self):
        row = dict(events=["pos_vector_time issue_ns=4 emit_ns=8 longest=1"], wall_ns=10)
        self.assertEqual(clock(row)[0]["longest"], 1)
        with self.assertRaises(ValueError):
            clock(dict(row, wall_ns=7))
        with self.assertRaises(ValueError):
            clock(dict(row, events=row["events"] * 2))

    def test_adversarial_splits_at_both_depths(self):
        cases = adversaries()
        self.assertEqual(len(cases), 192)
        self.assertEqual(cases["1/16"]["dyadic"]["longest"], 93)
        self.assertEqual(cases["1/16"]["deferred"]["longest"], 9)
        self.assertEqual(cases["2/29"]["deferred"]["longest"], 65)
        self.assertEqual(max(row["first"]["extra"] for row in cases.values()), 0)

    def test_624_physical_trials_and_per_case_timing(self):
        folder = RESULTS / "vldb-pos-dyadic-v1"
        raw = gzip.decompress((folder / "certificate.json.gz").read_bytes())
        self.assertEqual(sha256(raw).hexdigest(),
                         "5bb9295d89934cd08bfa65093a327548fafbff651199a23ad13b6fabaf0d51af")
        result = check(folder)
        self.assertEqual(result, json.loads(raw))
        self.assertEqual(result["summary"], json.loads((folder / "summary.json").read_bytes()))
        self.assertEqual(result["summary"]["outputs"], 546)
        self.assertEqual(result["summary"]["vetoes"], 78)
        self.assertEqual(clocks(folder), json.loads((folder / "issue-clocks.json").read_bytes()))
        for cell in result["controls"].values():
            for mode in ("dyadic", "deferred"):
                self.assertEqual(cell[mode]["writes"], cell["pool"]["writes"])
                self.assertEqual(cell[mode]["copies"], cell["preserve"]["copies"])
                self.assertLessEqual(cell[mode]["longest"], 64)
