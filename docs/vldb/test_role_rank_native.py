"""Protect per-order and per-guard claims from a pooled match."""

from copy import deepcopy
import unittest

from . import role_rank_native as replay


class Ordered(unittest.TestCase):
    def setUp(self):
        self.ranks = dict(headers=2, fresh=7, scans=2, successful=1, insertion=1, newest=3,
                          low=1, high=4, occupied=8, steady=8, transient=8, grows=2, copied=0)
        self.row = dict(policy="Meeting", reuse="oldest",
                        history=dict(pushes=8, grows=2, copy_bound_words=0, peak_header_bytes=64,
                                     peak_bytes=64, peak_capacity_bytes=64, transient_bytes=64,
                                     restarts=2, probes=1, hits=1, table_transient_bytes=220),
                        tables=dict(meeting_probes=8, peak_bytes=145, peak_capacity_bytes=205),
                        search=dict(peak_records=28), ns=0)

    def check(self, row):
        return replay.history(row, self.ranks, 8, "oldest")

    def test_no_pooling(self):
        self.assertEqual(self.check(self.row), 8)
        # Preserve total probes by exchanging a fresh and resumed call.
        self.row["history"]["probes"] += 1
        with self.assertRaises(ValueError):
            self.check(self.row)

    def test_every_field(self):
        for k in self.row["history"].keys() - {"table_transient_bytes"}:
            copy = deepcopy(self.row)
            copy["history"][k] += 1
            with self.subTest(key=k), self.assertRaises(ValueError):
                self.check(copy)

    def test_direction(self):
        b = deepcopy(self.row)
        b["ns"] = 99999
        b["reuse"] = "newest"
        b["tables"]["meeting_probes"] += 2
        b["history"]["probes"] += 2
        self.assertEqual(replay.history(b, self.ranks, 8, "newest"), 8)
        self.assertEqual(replay.isolate(self.row, b, "direction")["oldest_lower"], 1)
        b["history"]["pushes"] += 1
        with self.assertRaises(ValueError):
            replay.isolate(self.row, b, "direction")

    def test_hash_envelope(self):
        row = {k: v for k, v in self.row.items() if k not in ("history", "reuse")}
        for cost in (8, 10, 11):
            row["tables"]["meeting_probes"] = cost
            self.assertEqual(replay.history(row, self.ranks, 8, None), 0)
        for cost in (7, 12):
            row["tables"]["meeting_probes"] = cost
            with self.assertRaises(ValueError):
                replay.history(row, self.ranks, 8, None)

    def test_alignment(self):
        row = {k: deepcopy(v) for k, v in self.row.items() if k not in ("history", "reuse")}
        row["tables"]["peak_bytes"] -= 64
        row["tables"]["peak_capacity_bytes"] -= 64
        replay.isolate(row, self.row, "history")
        row["tables"]["peak_bytes"] -= 1
        with self.assertRaises(ValueError):
            replay.isolate(row, self.row, "history")

    def test_strict_interior_peak(self):
        costs = dict(ordered=28, compact_ordered_peak_bytes=145,
                     compact_ordered_peak_capacity_bytes=205,
                     compact_ordered_table_transient_bytes=220, live=2,
                     growth=188, capacity=120, occupied=98)
        self.row["projection"] = "Raw"
        self.row["selection"] = dict(occupied=98, capacity=120, cursor_extra=48, extra_peak=216)
        replay.aligned_peak(self.row, costs, False, True)
        for group, key in (("search", "peak_records"), ("tables", "peak_bytes"),
                           ("tables", "peak_capacity_bytes"), ("history", "table_transient_bytes"),
                           ("selection", "occupied"), ("selection", "capacity"),
                           ("selection", "extra_peak"), ("selection", "cursor_extra")):
            changed = deepcopy(self.row)
            changed[group][key] += 1
            with self.subTest(field=key), self.assertRaises(ValueError):
                replay.aligned_peak(changed, costs, False, True)

    def test_all_aligned_controls(self):
        packet = replay.guard.read(replay.trail.PACKET)
        self.assertEqual(replay.trail.verify(packet), dict(comparisons=2208, unaligned=56))
        case = next(iter(packet["panels"].values()))
        with self.assertRaises(ValueError):
            replay.trail.decode(case + [case[0]])

    def test_packing_direction_and_joint_costs(self):
        a = deepcopy(self.row)
        a.update(search=dict(pairs=7), selection=dict(extra_peak=10))
        b = deepcopy(a)
        b["search"]["pairs"] += 3
        b["selection"]["extra_peak"] -= 1
        self.assertEqual(replay.isolate(a, b, "packing"),
                         dict(fewer_visits=0, more_visits=1, saved_pairs=-3, smaller=0,
                              larger_selection=0, smaller_selection=1, tradeoff=0))
        a["tables"]["peak_bytes"] -= 1
        self.assertEqual(replay.isolate(b, a, "packing"),
                         dict(fewer_visits=1, more_visits=0, saved_pairs=3, smaller=1,
                              larger_selection=1, smaller_selection=0, tradeoff=1))
