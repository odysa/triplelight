"""Validate registered scope rows and deliberately over-tight phase layouts."""
from copy import deepcopy
import unittest

from phase_collect import decode
from phase_replay import expected, verify


class Schema(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = list(expected())

    def test_prior_matrix_and_adversaries(self):
        self.assertEqual(len(self.rows), 1200)
        for buffers, work in self.rows:
            if work["arm"] not in ("forward", "aligned") or work["phase"]:
                self.assertEqual(buffers["allocations"], 1)
            elif work["case"] in ("two", "three"):
                count = 2 if work["case"] == "two" else 3
                self.assertEqual((buffers["allocations"], buffers["maximum"], buffers["table"],
                                  buffers["peak"], buffers["volume"]),
                                 (count, 8383, 48, 8383, 7849 + 8383*(count-1)))
            else:
                self.assertLess(buffers["peak"], work["scratch"])
        with self.assertRaises(ValueError):
            decode(b"scope_index table=16\n")

    def test_short_and_mispriced_observations(self):
        for request in self.rows:
            charge, work = request
            held = work["slot"] if not work["phase"] else 0
            heap = dict(heap_peak=held+charge["maximum"], heap_volume=held+charge["volume"], live=held)
            entry = (dict(**charge, **heap), work)
            verify(entry, request)
            for field in ["peak", "table", "maximum", "volume"]:
                changed = deepcopy(entry)
                changed[0][field] += 1
                with self.assertRaises(ValueError):
                    verify(changed, request)
            if heap["heap_peak"]:
                changed = deepcopy(entry)
                changed[0]["heap_peak"] -= 1
                with self.assertRaises(ValueError):
                    verify(changed, request)
            changed = deepcopy(entry)
            changed[1]["digest"] = "0" * 64
            with self.assertRaises(ValueError):
                verify(changed, request)
