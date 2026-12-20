"""Negative controls on the paired-orbit report."""
import unittest

from open_effects import paired, timing
from orbit_effects import blocks, measured, sensitivity


class Effects(unittest.TestCase):
    def test_no_ratio_when_no_completed_pair(self):
        failure = {"memory_limit": 16}
        values = {"a": {"x": failure, "y": 2}, "b": {"x": 1, "y": failure}}
        self.assertEqual(paired(values, "a", "b"), dict(common=[], gained=["x"], lost=["y"], paired=None))
        self.assertEqual(blocks({}, [], "http", "a"), {})
        routes = {"a": {"x": {"status": "memory_limit"}, "y": {"status": "ok"}},
                  "b": {"x": {"status": "ok"}, "y": {"status": "memory_limit"}}}
        self.assertEqual(timing({"query_ms_or_status": values}, routes, "b")["a"], paired(values, "a", "b"))
        values["a"]["x"] = {"memory_limit": 15}
        with self.assertRaises(ValueError):
            timing({"query_ms_or_status": values}, routes, "b")

    def test_failed_wall_time_and_unmeasured_warmups(self):
        sample = dict(repeat=0, status="ok", ids_ns=1000, wall_ns=1000, hwm_bytes=12)
        data = [dict(sample, repeat=-1, hwm_bytes=15), sample, dict(sample, status="memory_limit", wall_ns=3000)]
        result = measured(data, "ids")
        self.assertEqual(result["attempts"], 2)
        self.assertEqual(result["completed"], 1)
        self.assertEqual(result["serial_qps"], 250000)
        self.assertEqual(result["p99_ms"], .001)
        self.assertEqual(result["worker_high_water"], 15)

    def test_sign_changes_and_missing_rotation(self):
        def samples(ns):
            return [dict(repeat=i % 3, id="k", block=b, status="ok", ids_ns=ns[b])
                    for b in (0, 1) for i in range(6)]
        data = {"open-compact": samples([8, 4]), "open-orbit": samples([4, 8])}
        checked = blocks(data, ["k"], "ids", "open-compact")
        self.assertEqual(checked["geomean"], [2, .5])
        self.assertEqual(checked["mixed"], ["k"])
        data["open-orbit"].pop()
        with self.assertRaises(ValueError):
            blocks(data, ["k"], "ids", "open-compact")

    def test_sensitivity_drops_both_directions_and_scales(self):
        a = {"cycle-miss-16-forward": 9, "cycle-miss-192-reverse": 4, "chain-16-forward": 2}
        groups = sensitivity({"open-compact": a, "open-orbit": {k: 1 for k in a}}, list(a))
        self.assertEqual(groups, {"cycle-miss": 2, "chain": 6})
