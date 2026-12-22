"""Check the additional fallback fields without consulting any worker receipts."""

from collections import Counter
from unittest import TestCase

from . import role_payment as p


class Payment(TestCase):
    def test_short_gap(self):
        prior = "0 2 0 2 2 0 0 31 3"
        events = "0 2 0 2 2 0 0 287 2 0 2 0 2 2 0 0 799 1"
        self.assertEqual(p.classify(events, prior, ""), "2 0 1 0 0 0")
        for invalid in (events + " " + events, events.replace("799", "31"), events.replace("799", "1055")):
            with self.assertRaises(ValueError):
                p.classify(invalid, prior, "")
        with self.assertRaisesRegex(ValueError, "both tests"):
            p.classify(events.replace("2 2 0 0", "2 1 0 0"), prior, "")

    def test_singletons(self):
        prior = "0 1 0 1 1 0 0 27 5"
        events = "0 1 0 1 1 0 0 1371 2 0 1 0 1 1 0 0 1755 3"
        self.assertEqual(p.classify(events, prior, "2 0"), "0 0 0 0 2 3")
        with self.assertRaisesRegex(ValueError, "residual verdict"):
            p.classify(events, prior, "3 0")

    def test_partition(self):
        fees = "2 3 4 5 6 7"
        meter = Counter(
            empty=15,
            clear=4,
            edge_miss=5,
            edge_hit=3,
            middle_hit=3,
            middle_miss=2,
            examined=13,
            long_axis=4,
            multiple=10,
            calls=46,
        )
        price = p.charge(meter, fees)
        self.assertEqual(
            (price["exterior"], price["boundary"], price["gap"], price["interior"]), (2, 6, 4, 10)
        )
        self.assertEqual(price["filtered_miss"], 9)
        for invalid in ("", fees + " 1", "2 3 4 5 8 7", "2 3 4 5 14 -1"):
            with self.assertRaises(ValueError):
                p.charge(meter, invalid)
