"""Reject missing, stale and ambiguous rows; independently verify the direct-placement geometry."""
from copy import deepcopy
import unittest

from acquire_collect import PROTOCOL,decode
from acquire_model import fixture,rows
from acquire_release import summarize


class Acquire(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = dict(index=fixture(),revision="1"*40,protocol=PROTOCOL,worker="2"*64,rows=list(rows()))

    def test_all_frames_and_boundaries(self):
        self.assertEqual(len(self.data["rows"]),1152)
        checked = summarize(self.data)
        self.assertTrue(all(c["phases"] == 288 for c in checked["totals"].values()))
        for key in ("split_adds_0","split_adds_1","split_adds_2"):
            self.assertGreater(checked["paired"][key],0)
        vector = checked["totals"]["vector"]
        plain = checked["totals"]["copy"]
        self.assertEqual(vector["into_slot"],plain["copied"])
        self.assertEqual(plain["transferred"],vector["transferred"])
        self.assertEqual(vector["copied"],0)

    def test_rejected_drift(self):
        for key in ("rows","transferred","copied","matched","into_slot","groups","shorts","vector"):
            data = deepcopy(self.data)
            data["rows"][0][key] += 1
            with self.assertRaises(ValueError):
                summarize(data)
        with self.assertRaises(ValueError):
            summarize(dict(self.data,rows=self.data["rows"][:-1]))
        with self.assertRaises(ValueError):
            summarize(dict(self.data,index=dict(fixture(),sha="f"*64)))

    def test_distinguish_output_and_arbitrary_diagnostics(self):
        for bad in (b"acquire_index frames=1 frames=2",b"acquire_index frames=1\nacquire path=home",
                    b"acquire_index frames=1\nacquire case=user", b"other foo=1"):
            with self.assertRaises(ValueError):
                decode(bad)
