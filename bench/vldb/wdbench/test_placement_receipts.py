"""Reconstruct both reported optima and guard the differences from conditional upper bounds."""
from hashlib import sha256
import json
import unittest

from placement_replay import FILE, backward, check_plan, read, replay


class PlacementProof(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = read(FILE)
        cls.report = replay(cls.data)

    def test_frozen_proof(self):
        self.assertEqual(sha256(FILE.read_bytes()).hexdigest(),
                         "d9f45c2f1f5c1fd934cb31f4c98d107c0ffe8fa23a8d5e84f1af04a16909474b")
        encoded = (json.dumps(self.report, sort_keys=True, indent=2)+"\n").encode()
        self.assertEqual(sha256(encoded).hexdigest(),
                         "9f8bd8665d0bc8f93f4da22fd40ec7447078c0adb22fbbe510164c4dfe414efd")
        self.assertEqual(sum(r["candidates"] for r in self.report.values()), 24043386)
        self.assertEqual(sum(r["boxes"] for r in self.report.values()), 158434)
        for name, case in self.data["cases"].items():
            self.assertFalse(self.report[name]["nodes"]["pending"])
            # Initial replay read an absent split count as an exceptional
            # condition. An unsplit root contributes exactly one visited box.
            single = [r["tested"] for r in case["tree"] if "split" not in r["nodes"]]
            self.assertTrue(single)
            self.assertEqual(set(single), {1})

    def test_terminal_and_prefix(self):
        for name, goal, edge, exact, peak, calls in (
            ("corpus", "terminal", 1250085, 1250973, 3, 219),
            ("corpus", "prefix", 1206495, 1206984, 0, 218),
            ("reverse", "terminal", 1285724, 1285724, 6, 219),
            ("reverse", "prefix", 1108438, 1108513, 0, 213),
        ):
            row = self.report[name]["scores"][goal]
            self.assertEqual((row["edge"], row["guaranteed"], row["upper"]), (edge, exact, exact))
            self.assertEqual((row["witness"]["peak"], row["witness"]["calls"]), (peak, calls))

    def test_intermediate_excess_inside_one_lifetime(self):
        rows = {(0,1): [(-1, 2, 110, 230), (-1, 0, 80, 200)]}
        self.assertEqual(backward(rows, 5, False), 110)
        self.assertEqual(backward(rows, 5, True), 80)
        wrong = dict(saved=80, calls=4, peak=0, steps=[(0,1,-1,0,80,230)])
        with self.assertRaisesRegex(ValueError, "infeasible selected"):
            check_plan(rows, wrong, "prefix")
