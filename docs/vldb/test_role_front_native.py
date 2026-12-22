"""Check all header predictions against the old simultaneous cuts and charge alias exposure."""

from collections import Counter
from unittest import TestCase

from . import role_front_native as replay, role_front_width as width


class Evidence(TestCase):
    def test_logical_pressure(self):
        report = replay.front.verify()
        self.assertEqual([report[k]["implicit_occupied_lower"] for k in ("panels", "extras")],
                         [1248, 896])
        self.assertEqual([report[k]["implicit_capacity_lower"] for k in ("panels", "extras")],
                         [1132, 885])

    def test_widths_cross_fallback(self):
        for n in width.width.WIDTHS:
            for policy in width.width.DIRECTIONS:
                old, new = [width.expected(n, policy, arm) for arm in width.VARIANTS]
                self.assertEqual(old["selection"]["extra_peak"], new["selection"]["extra_peak"])
                difference = [u-v for u, v in zip(old["rank_mask"]["aligned"],
                                                   new["rank_mask"]["aligned"], strict=True)]
                self.assertEqual(difference, [8, 8] if n <= 128 else [0, 0])

    def test_traffic_unchanged(self):
        receipt = dict(policy="Meeting", search=dict(suppressed=2, alias_reads=2),
                       tables=dict(meeting_probes=3))
        old = Counter(idle=0, width=7)
        now = Counter(idle=0, width=7, occupied_saved=8)
        self.assertEqual(replay.pair((receipt, old), (receipt, now))["skipped"], 1)
        other = dict(receipt, tables=dict(meeting_probes=4))
        self.assertEqual(replay.pair((receipt, old), (other, now))["probe_changes"], 1)
        other = dict(receipt, search=dict(suppressed=0, alias_reads=2))
        with self.assertRaisesRegex(ValueError, "different traversal"):
            replay.pair((receipt, old), (other, now))
        old["width"] = now["width"] = 129
        with self.assertRaisesRegex(ValueError, "invalid borrowing delta"):
            replay.pair((receipt, old), (receipt, now))

    def test_borrowed_pin(self):
        previous = replay.previous
        key = "Marks", "Forward", 0
        item = {"borrowed": {key: dict(largest_axis=32, header=8, cursor_extra=8,
                                       extra_peak=200, occupied=102, capacity=207)}}
        row = dict(rank_mask=dict(largest_axis=32, aligned=[102, 207]),
                   selection=dict(cursor_extra=8, extra_peak=200))
        previous.reserved(row, item, key, "borrowed", replay.front.header)
        with self.assertRaisesRegex(ValueError, "unregistered layout"):
            previous.reserved(row, item, key, "borrowed", replay.front.prior.header)
