"""Offline regression and tamper checks for the two fixed captures."""

import struct
import unittest
from hashlib import sha256
from copy import deepcopy

import live
import replay
from summarize import report


class ReplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry, cls.rows = replay.load()
        cls.panels = replay.verify(cls.registry, cls.rows)
        cls.result = report(cls.rows, cls.panels)

    def test_registered_packets_and_control_images(self):
        packets = live.inputs(self.registry, self.panels)
        for name, panel in self.panels.items():
            if panel["family"] not in ("alias", "hub"):
                continue
            k = int(name.rsplit("-", 1)[1])
            c = (live.alias_control if panel["family"] == "alias" else live.hub_control)(k)
            rows = b"".join(struct.pack("<QQQ", s, 0, t) for s, t in c.edges)
            self.assertEqual(sha256(rows).hexdigest(), panel["rows_digest"])
            self.assertEqual(packets[name]["predicate"], 0)
            self.assertEqual(packets[name]["left"], [[s, 1] for s in c.sources])
            self.assertEqual(packets[name]["right"], [[t, 1] for t in c.targets])
            self.assertEqual(c.rounds, tuple(panel["expected"][a]["forward"] for a in replay.ARMS["guard"]))

    def test_changed_request_commitment(self):
        registry = deepcopy(self.registry)
        key = next(iter(registry["stream"]["plan"]["queries"]))
        registry["stream"]["plan"]["queries"][key] = "0" * 64
        with self.assertRaises(ValueError):
            live.inputs(registry, self.panels)

    def test_complete(self):
        for study, counts in (("guard", (165, 990)), ("stream", (275, 2750))):
            out = self.result[study]
            self.assertEqual((out["calibration"], out["scored"]), counts)
            self.assertEqual(len(set(out["groups"]) & set(self.panels)), 55)

    def test_missing_extra_and_misordered_calls(self):
        for rows in (self.rows[:-1], self.rows + self.rows[:1], self.rows[1:] + self.rows[:1]):
            with self.assertRaises(ValueError):
                replay.verify(self.registry, rows)

    def test_wrong_plan(self):
        registry = deepcopy(self.registry)
        registry["guard"]["plan"]["plan"]["role-citations"]["expected"]["raw"]["mass"] += 1
        with self.assertRaisesRegex(ValueError, "plan digest"):
            replay.verify(registry, self.rows)

    def test_output_mutations(self):
        # Slot 2 is a guarded calibration. Slot 1159 is the first guarded stream calibration.
        changes = [
            (2, "calibration", False, "assignment"),
            (2, "process.status", "timeout", "process"),
            (2, "worker.mass", "0", "oracle"),
            (2, "worker.search.events", [2, 0], "oracle"),
            (2, "worker.search.starts", [2, 0], "oracle"),
            (2, "worker.selection.fallback", True, "selected cells"),
            (2, "worker.selection.cells", 0, "selected cells"),
            (2, "worker.projection", "Stream", "configuration"),
            (2, "worker.ns", 0, "clock"),
            (2, "worker.ns", self.rows[2]["worker"]["ns"] + 1, "capture seal"),
            (1159, "worker.prepare.mask_bytes", 1, "stream preparation"),
            (-1, "process.wall_ns", self.rows[-1]["process"]["wall_ns"] + 1, "capture seal"),
        ]
        for slot, path, value, reason in changes:
            with self.subTest(path=path, reason=reason):
                rows = self.rows.copy()
                rows[slot] = deepcopy(rows[slot])
                target = rows[slot]
                keys = path.split(".")
                for k in keys[:-1]:
                    target = target[k]
                target[keys[-1]] = value
                with self.assertRaisesRegex(ValueError, reason):
                    replay.verify(self.registry, rows)

    def test_matched_logical_work(self):
        # Repetitions are deterministic for these counters. Costs can still differ by layout.
        guard = self.result["guard"]["groups"]
        stream = self.result["stream"]["groups"]
        for label in self.panels:
            a, b = guard[label]["metrics"], stream[label]["metrics"]
            for field in ("events", "rounds", "decoded", "read_bytes", "peak_records"):
                for arm in ("R", "I", "G"):
                    values = a[field][arm]["blocks"] + b[field][arm]["blocks"]
                    self.assertEqual(len(set(values)), 1, (label, field, arm))
            for field in ("events", "rounds", "decoded"):
                for arm in ("I", "G"):
                    self.assertEqual(b[field][arm], b[field]["S" + arm], (label, field, arm))

    def test_block_sums_and_sensitivity(self):
        groups = self.result["stream"]["groups"]

        def ratio(label, clock, pair):
            return round(groups[label]["metrics"][clock][pair]["median"], 4)

        self.assertEqual(ratio("ordinary/role", "count_ns", "R/SG"), 0.8350)
        self.assertEqual(ratio("ordinary/role", "prepared_ns", "G/SG"), 8.3469)
        self.assertEqual(ratio("ordinary/role/one-per-image", "prepared_ns", "G/SG"), 2.5553)
        self.assertEqual(ratio("ordinary/role/no-YAGO", "prepared_ns", "G/SG"), 1.1012)
        self.assertEqual(ratio("supplemental/role/no-collision", "count_ns", "R/SG"), 0.9274)
        self.assertEqual(ratio("ordinary/joint/no-b5", "count_ns", "SI/SG"), 1.0112)
        self.assertEqual(groups["ordinary/role"]["metrics"]["events"]["G"]["blocks"], [637228] * 10)
        self.assertIsNone(groups["ordinary/joint"]["metrics"]["prepare_read_bytes"]["G/SG"])
        self.assertEqual(groups["ordinary/joint"]["blocks"], list(range(1, 11)))
        self.assertEqual(
            [i for _, i in self.result["stream"]["largest_wall_minus_cpu_seconds"][:2]], [1378, 1377]
        )


if __name__ == "__main__":
    unittest.main()
