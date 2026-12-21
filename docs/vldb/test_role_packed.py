"""Capacity, conversion and migration controls for deterministic literal sets."""

from copy import deepcopy
import json
import unittest

from . import role_packed as pack


class Prices(unittest.TestCase):
    def test_every_first_outlier(self):
        """Two simultaneous cursor widths are independent. Exhaust the local transition."""
        for lift in [None, *range(1, 1025)]:
            old_width, old_cap, moved = 4, 0, 0
            for n in range(1, 1025):
                width = 8 if lift and n >= lift else 4
                cap = pack.capacity(n)
                if width != old_width or cap != old_cap:
                    moved += n-1
                    self.assertLessEqual(2*old_width*old_cap + width*cap, 2*width*cap)
                self.assertEqual(pack.movement(n, lift if width == 8 else None), moved)
                self.assertLess(moved, 3*n)
                old_width, old_cap = width, cap

    def test_strict_boundaries(self):
        for p in range(25):
            filled = 7 << p
            self.assertEqual(pack.movement(filled+2, filled+2), 3*(filled+2)-9)
            self.assertEqual(pack.movement(filled+1, filled+1), 2*(filled+1)-6)
        for bad in (0, 4):
            with self.assertRaises(ValueError):
                pack.movement(3, bad)

    def test_profiles(self):
        data = json.loads(pack.PACKET.read_bytes())
        summary = pack.verify(data)
        ordinary = summary["panels"]
        self.assertEqual(ordinary["reference"]["n"], 312)
        self.assertEqual(ordinary["reference"]["baseline"], 517888)
        self.assertEqual(ordinary["native"]["staged"], 517888)
        self.assertEqual(ordinary["reference"]["ordinary_exceeds"], 242)
        self.assertEqual(ordinary["native"]["excess"], 288)
        self.assertEqual(ordinary["last"]["lifted"], 24)
        self.assertEqual(summary["extras"]["reference"]["n"], 240)

    def test_invalid_migration(self):
        key = "Marks", 0
        label = "joint-citations"
        packet = json.loads(pack.PACKET.read_bytes())
        journal = json.loads(pack.scans.PACKET.read_bytes())
        control = pack.scans.decode(journal["panels"][label])[key]
        common, profiles = pack.decode(packet["panels"][label])[key]
        for field in ("staged", "copied_bytes", "converted", "lifts"):
            edit = deepcopy(profiles)
            edit["native"][field] = 1 << 46
            with self.subTest(field=field), self.assertRaises(ValueError):
                pack.check(common, edit, control)
