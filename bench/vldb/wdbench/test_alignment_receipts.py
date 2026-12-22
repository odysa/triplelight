"""Validate source anchors, exposure counts and opportunities in the released alignment proof."""
import json
import unittest

from alignment_replay import FILE, SHA256, metrics, read, replay, validate
from prepare import digest


class Receipt(unittest.TestCase):
    def test_frozen_archive(self):
        self.assertEqual(digest(FILE.read_bytes()),SHA256)
        panels = replay(read(FILE))
        self.assertEqual((panels["native"]["openings"],panels["unique"]["openings"],
                          panels["all"]["openings"]),(48,5684,54870))
        self.assertEqual((panels["native"]["forward"],panels["native"]["optimal"]),(113,84))
        self.assertEqual((panels["gated"]["mandatory"],panels["gated"]["aligned"],
                          panels["gated"]["ambiguous"]),(5569,6229,899))
        self.assertEqual(digest((json.dumps(panels,sort_keys=True,indent=2)+"\n").encode()),
                         "06d1ae5c81c7dac3bf7bf8b3bc6ebe76cd735521bb9c65debb7cc26109a45dc9")

    def test_tampered_budget_or_slicing(self):
        row = [1,1,1,1,1,1,3,3,3,3,2,1,1]
        self.assertEqual(validate(row).scalar,3)
        for i,value in [(5,0),(6,2),(9,2),(11,2),(8,True)]:
            edited = row.copy()
            edited[i] = value
            with self.assertRaises(ValueError):
                validate(edited)
        narrower = [0,1,1,1,1,1,2,2,2,2,1,1,1]
        self.assertEqual(metrics(row,narrower)["clipped"],2)
        with self.assertRaises(ValueError):
            metrics(narrower,row)
