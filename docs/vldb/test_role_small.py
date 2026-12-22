"""Independent finite envelope, mask width and activation checks."""

from itertools import product
import json
import unittest

from . import role_small as small


def table(k, extra):
    return (16*(k+extra), 48*(k+extra), 16*k, 48*k)


class Small(unittest.TestCase):
    def test_every_header_against_explicit_interleavings(self):
        for before, pair, after, setup in product(range(4), range(4), range(4), (0, 32, 192)):
            events = [(1, table(1, before)), (2, table(2, pair)), (1, table(1, after))]
            cuts = [tuple(max(values[i] for live, values in events if live == k) for i in range(4))
                    for k in (1, 2)]
            row = dict(occupied=40, capacity=64, growth=64 + setup)
            for field in (2, 3):
                def explicit(column, size):
                    base = 64 if field == 3 else 40
                    return max([row["growth"] if field == 3 else base]
                               + [base+size*live+values[column] for live, values in events])
                ceiling = explicit(field-2, 16)
                allowed = small.threshold(row, cuts, field)
                for h in (0, 16, 24, 32, 48, allowed, allowed+1):
                    price = small.peak(row, cuts, field, h)
                    self.assertEqual(price, explicit(field, h))
                    self.assertEqual(price <= ceiling, h <= allowed)

    def test_independent_maxima_can_disagree(self):
        row = dict(capacity=128, growth=192)
        cuts = [(112, 224, 112, 224), (32, 96, 32, 96)]
        self.assertEqual(small.peak(row, cuts, 3, 16), 128 + 224 + 16)
        self.assertNotEqual(small.peak(row, cuts, 3, 16), 128 + 224 + 2*16)
        self.assertEqual(small.threshold(row, cuts, 3), 16)

    def test_setup_larger_and_no_cursors(self):
        row = dict(occupied=80, capacity=128, growth=320, live=0)
        self.assertIsNone(small.threshold(row, [], 3))
        self.assertEqual(small.selection(row, 48), 320)
        self.assertEqual(small.peak(row, [], 3, 48), 320)
        self.assertEqual(small.peak(row, [], 2, 48), 80)
        self.assertEqual(small.threshold(row, [table(1, 0)], 3), 144)

    def test_absent_owner_can_change_dispatch(self):
        for n in (16, 32, 64, 128):
            axes = {("Group", 0): (1, [0]), ("Group", 1): (n+1, list(range(n)))}
            width = small.owners(axes, "Marks")
            self.assertEqual(width, n+1)
            self.assertEqual(small.cursor_bytes(width), 48 if n < 128 else 16)
        self.assertEqual(small.cursor_bytes(16), 16)
        self.assertEqual(small.cursor_bytes(16, False), 48)

    def test_inventory(self):
        report = small.verify(json.loads(small.PACKET.read_bytes()))
        self.assertEqual(report["panels/small"]["n"], 1248)
        self.assertEqual(report["extras/small"]["n"], 752)
        self.assertEqual(report["extras/large"]["n"], 192)
        self.assertEqual(report["extras/fallback"]["n"], 16)
        for key in ("panels/small", "extras/small"):
            self.assertEqual(report[key]["capacity_map_more"], 0)
            self.assertEqual(report[key]["occupied_map_more"], 0)

    def test_bad_stream(self):
        for lines in (["Raw Meeting 0 1"], ["Stream Forward 1"], ["Raw Reverse 0"] * 2):
            with self.assertRaises(ValueError):
                small.decode(lines)
