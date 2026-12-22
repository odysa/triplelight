"""Anchor the complete anonymous width study and all measured adverse controls."""
from hashlib import sha256
import json
import unittest

from flank_replay import FILE, read, replay


class Receipts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = read(FILE)
        cls.report = replay(cls.data)

    def test_integrity_and_coverage(self):
        self.assertEqual(sha256(FILE.read_bytes()).hexdigest(),
                         "1ce8f867a213639ff00d996a1316eeec280aa1e51eeb15759427a87696092911")
        raw = (json.dumps(self.report, sort_keys=True, indent=2) + "\n").encode()
        self.assertEqual(sha256(raw).hexdigest(),
                         "e12a20ede9f5be557fcb508e45731554b113e76af3ffb2da17285c6a381dd705")
        self.assertEqual((self.report["axes"], self.report["widths"], self.report["windows"]),
                         (95, 12156, 1125))
        self.assertEqual(self.report["minimum_frame"], 315)

    def test_both_frozen_controls_and_heap_regressions(self):
        ordinary, bad = (self.report["native"][k] for k in ("ordinary", "adverse"))
        self.assertEqual((ordinary["calls"], ordinary["descriptors"], ordinary["separate"]),
                         (452, 84, 1859968))
        self.assertEqual((ordinary["old_probes"], ordinary["new_probes"]), (95539, 16270))
        self.assertEqual((ordinary["shrink"], ordinary["exact"]), (3351657, 3095815))
        self.assertEqual((ordinary["opening_increased"], ordinary["sequence_higher"]), (18, 16))
        self.assertEqual((ordinary["both_max"], ordinary["arena_max"]), (172673, 172721))
        self.assertEqual((bad["refused"], bad["rescued"], bad["arena_refused"]), (2, 2, 0))
        self.assertEqual((bad["both_max"], bad["arena_max"]), (8826, 8826))

    def test_weighted_transfer_and_scopes(self):
        for sample, count, failures in (("unique", 5684, 17), ("occurrences", 54870, 329)):
            for which in ("full", "core"):
                item = self.report[sample][which]
                self.assertEqual((item["count"], item["refused"], item["rescued"]),
                                 (count, failures, failures))
                self.assertEqual((item["arena_refused"], item["extra_refused"]), (0, 0))
        full = self.report["occurrences"]["full"]
        self.assertEqual((full["calls"], full["extra_calls"]), (71183, 96463))
        self.assertEqual((full["heap_higher"], full["heap_delta"]), (18248, 580378))
