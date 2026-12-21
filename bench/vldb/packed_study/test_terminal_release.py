"""Verify the frozen panel, output interval hashes and adverse view counts."""
from hashlib import sha256
import gzip
import json
import unittest

from check_output import RESULTS
from terminal_schedule import POLICIES


class Transfer(unittest.TestCase):
    def test_archive(self):
        raw = gzip.decompress((RESULTS/"vldb-pos-terminal-v1/certificate.json.gz").read_bytes())
        self.assertEqual(sha256(raw).hexdigest(),
                         "97dd54795dee593943158929e5e5ee719d77d2d6b24f20d9326bf5c86128a506")
        archive = json.loads(raw)
        self.assertEqual(len(archive["inputs"]), 51)
        refused = {}
        for label, spec in archive["inputs"].items():
            plans = spec["plans"]
            self.assertEqual(tuple(plans), POLICIES)
            base, guard = plans["baseline"], plans["guarded"]
            self.assertEqual(guard["calls"], base["calls"])
            self.assertLess(guard["inserted"], base["inserted"])
            self.assertEqual(guard["bitmap"], (spec["frames"]+7)//8)
            if guard["denied"]:
                refused[label] = guard["guarded_bytes"]
            for mode, row in plans.items():
                if mode != "natural-direct":
                    self.assertEqual(base["ends"], row["ends"])
                self.assertEqual(row["inserted"]+row["direct_bytes"], spec["bytes"])
        self.assertEqual(refused, {"skew": 384, "64-plus-one": 512})
        original = archive["totals"]["measured"]
        self.assertEqual(original["guarded"]["views_higher"], 21)
        self.assertEqual(original["guarded"]["views"]-original["baseline"]["views"], 730)
        self.assertEqual(archive["totals"]["transfer"]["guarded"]["inserted"], 17_113_174)
