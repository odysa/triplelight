"""Reject mis-priced guards and preserve nondeterminism only inside the unordered envelope."""

from collections import Counter
from copy import deepcopy
from unittest import TestCase

from . import role_implicit_native as audit


class Controls(TestCase):
    def test_both_prices_required(self):
        key = ("Raw", "Paired", 0)
        record = dict(largest_axis=128, header=40, cursor_extra=40, extra_peak=336,
                      occupied=176, capacity=448)
        item = {"implicit": {key: record}}
        row = dict(rank_mask=dict(largest_axis=128, aligned=[176, 448]),
                   selection=dict(cursor_extra=40, extra_peak=336))
        audit.reserved(row, item, key)
        for section, field in (("rank_mask", "largest_axis"),
                               ("selection", "cursor_extra"), ("selection", "extra_peak")):
            altered = deepcopy(row)
            altered[section][field] += 1
            with self.assertRaises(ValueError):
                audit.reserved(altered, item, key)
        for i in (0, 1):
            altered = deepcopy(row)
            altered["rank_mask"]["aligned"][i] += 8
            with self.assertRaises(ValueError):
                audit.reserved(altered, item, key)
        record["header"] = 48
        with self.assertRaises(ValueError):
            audit.reserved(row, item, key)

    def test_independent_pairing(self):
        first = dict(policy="Meeting", tables=dict(meeting_probes=6))
        second = dict(policy="Meeting", tables=dict(meeting_probes=4))
        third = dict(policy="Meeting", tables=dict(meeting_probes=3))
        before = Counter(occupied_saved=32, capacity_saved=0, selection_saved=16)
        current = before + Counter(occupied_saved=8, capacity_saved=8)
        values, counts = audit.paired(first, second, third, before, current)
        self.assertEqual(counts, [6, 4, 3])
        self.assertEqual((values["finger_occupied_saved"], values["small_occupied_saved"]), (40, 8))
        self.assertEqual(values["small_selection_lower"], 0)
        self.assertEqual(audit.paired(first, first, first, before, current)[1], None)
        with self.assertRaises(ValueError):
            audit.paired(first, second, third, current, before)
        with self.assertRaises(ValueError):
            audit.paired(first, dict(second, events=1), third, before, current)
        with self.assertRaises(ValueError):
            audit.paired(*(dict(t, policy="Paired") for t in (first, second, third)), before, current)

    def test_entire_dispatch_ledger(self):
        forecast = audit.price
        packet = audit.guard.read(forecast.PACKET)
        cut = audit.guard.read(forecast.small.PACKET)
        log = audit.guard.read(forecast.trail.PACKET)
        axes = audit.guard.read(forecast.lineup.PACKET)
        checked = 0
        for group in ("panels", "extras"):
            for label, lines in packet[group].items():
                item = {"implicit": forecast.decode(lines), "cuts": forecast.small.decode(cut[group][label]),
                        "trail": forecast.trail.decode(log[group][label]),
                        "axes": forecast.lineup.decode(axes[group][label])}
                for key in item["trail"]:
                    mask, selected = audit.compact.predicted(item, key, forecast.header)
                    row = dict(rank_mask=mask, selection=selected)
                    audit.reserved(row, item, key)
                    checked += 1
        self.assertEqual(checked, 2208)
