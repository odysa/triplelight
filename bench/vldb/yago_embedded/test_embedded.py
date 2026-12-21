"""Check reciprocal ordering, immutable controls, typed coverage and median inclusion."""

from collections import Counter
from copy import deepcopy
import json
import unittest

from embedded_audit import audit, response
from embedded_packet import MODES, POLICIES, PUBLISHED, executions, policy, selections, settings, slots
from embedded_report import analyze, successes, unpack


ROOT = PUBLISHED.with_name("system-yago-v7")


class Schedule(unittest.TestCase):
    def test_reciprocal_order(self):
        for scale in ("compact", "expanded"):
            processes = list(executions(scale))
            self.assertEqual(len(processes), 34)
            for mode in MODES:
                keys = [[p["arm"] for p in processes if p["stage"] == stage and p["mode"] == mode]
                        for stage in (0, 1)]
                self.assertEqual(keys[0], keys[1][::-1])
                self.assertEqual(set(keys[0]), set(POLICIES))
            specs = selections(scale)[1]
            self.assertEqual(len(slots(specs, False)), 430)
            self.assertEqual(len(slots(specs, True)), 109)

    def test_primary_arms(self):
        self.assertEqual(settings("base"), {})
        self.assertEqual(settings("CFP"), policy()["query"]["auto"])
        self.assertEqual(settings("CFP"), settings("C") | settings("F") | settings("P"))
        with self.assertRaises(ValueError):
            settings("missing")

    def test_failed_initial_answer_excludes_all_later_times(self):
        _, specs, _ = selections("expanded")
        rows = [dict(label=key, phase=phase, status="ok") for phase, key in slots(specs, False)]
        finish = dict(blocked=None)
        self.assertEqual(len(successes(rows, finish)), 106)
        rows[2]["status"] = "memory_limit"
        self.assertNotIn("id-000", successes(rows, finish))
        self.assertEqual(len(successes(rows, finish)), 105)
        rows[1]["status"] = "mismatch"
        self.assertEqual(successes(rows, finish), {})


class Replay(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = unpack(ROOT / "ledger.json.gz")

    def test_full_receipt(self):
        report = analyze(self.data)
        self.assertEqual(report["timed"], Counter(ok=27_520))
        self.assertEqual(report["diagnostic"], Counter(ok=436))
        self.assertEqual(report, json.loads((ROOT / "summary.json").read_bytes()))

    def test_reject_damaged_frames(self):
        first = self.data["events"][3]
        spec = selections("compact")[1][first["label"]]
        bodies = self.data["bodies"]
        for changed in (dict(start=2), dict(id_rows=999), dict(typed=[1, "bad"]), dict(decisions={}),
                        dict(ids_ns=first["wall_ns"] + 1), dict(status="timeout")):
            with self.assertRaises(ValueError):
                response(dict(first, **changed), spec, "ids", bodies, {}, False)

    def test_mutated_stage(self):
        events = self.data["events"][:]
        events[2] = dict(events[2], mode="owned")
        with self.assertRaises(ValueError):
            audit(dict(self.data, events=events))

    def test_mutated_store(self):
        events = self.data["events"][:]
        events[1] = deepcopy(events[1])
        events[1]["metrics"]["snapshot"]["pos"]["sha256"] = "a" * 64
        with self.assertRaises(ValueError):
            audit(dict(self.data, events=events))


if __name__ == "__main__":
    unittest.main()
