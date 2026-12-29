"""Boundary and rejection tests. They use public observations only."""

from collections import Counter
from copy import deepcopy
from itertools import permutations
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from xml.etree import ElementTree

sys.path.insert(0, str(Path(__file__).resolve().parent))
import checks
import metrics
import verify


class Projection(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = checks.read()
        cls.report = metrics.summary(cls.data)

    def reject(self, name, index, **changes):
        data = deepcopy(self.data)
        data[name][index].update(changes)
        with self.assertRaises(ValueError):
            metrics.summary(data)

    def test_all_services(self):
        self.assertEqual(
            (
                self.report["assignments"],
                self.report["matches"],
                self.report["services"],
            ),
            (338, 260, 210),
        )
        self.assertEqual(len(self.report["controls"]), 24)
        for api in checks.APIS:
            group = [c for c in self.data["calls"] if c["api"] == api]
            self.assertEqual(
                Counter(c["status"] for c in group), {"match": 130, "memory_limit": 39}
            )
            self.assertEqual(len(self.report["confirmation"][api]["direct"]), 12)
        self.assertEqual(len(self.report["physical"]), 50)
        self.assertEqual(
            sum(p["sparse"] is not None for p in self.report["physical"]), 34
        )

    def test_balance_by_interface(self):
        jobs = [r for r in checks.schedule() if r["phase"] == "timed"]
        sides = []
        for api in checks.APIS:
            blocks = [
                [j["arm"] for j in jobs if j["api"] == api and j["block"] == i]
                for i in range(1, 17)
            ]
            self.assertTrue(
                all(
                    Counter(pos) == Counter(checks.ARMS * 4)
                    for pos in zip(*blocks, strict=True)
                )
            )
            adj = Counter((x, y) for row in blocks for x, y in zip(row, row[1:]))
            self.assertEqual(adj, {p: 4 for p in permutations(checks.ARMS, 2)})
            sides.append(blocks)
        self.assertEqual(sides[0], [r[::-1] for r in sides[1]])
        self.assertEqual([jobs[8 * i]["api"] for i in range(16)], list(checks.APIS) * 8)

    def test_schedule_tampering(self):
        for name in ("traces", "calls", "workers", "phases"):
            data = deepcopy(self.data)
            data[name].pop()
            self.assertRaises(ValueError, metrics.summary, data)
        self.reject("calls", 58, block=2)
        self.reject("calls", 59, sample="first")
        self.reject("calls", -1, phase="pilot")
        self.reject("workers", -1, unit=1)
        self.reject("phases", 2, audit_exit=0)

    def test_clock_tampering(self):
        self.reject("calls", 0, native_ns=0)
        self.reject("calls", 1, wall_ns=1)
        self.reject("calls", 2, native_ns=63_000_000_000)
        self.reject("calls", 3, wall_ns=63_000_000_001)
        self.reject("workers", 1, ready_ns=301_000_000_000)

    def test_no_payment_no_traversal(self):
        idx = next(
            i
            for i, t in enumerate(self.data["traces"])
            if t["mode"] == "dense" and t["decision"] == "declined"
        )
        self.reject("traces", idx, edge_seeks=1)
        self.reject("traces", idx, domain_complete=0)
        self.reject("traces", idx, decision="accepted", rows=235)
        self.reject("traces", idx, component_peak_bytes=0)

    def test_membership(self):
        sparse = self.report["physical"][0]["sparse"]
        self.assertEqual(
            (checks.hierarchy(checks.N), sparse["fixed_bytes"]), (22816, 51246)
        )
        self.assertEqual(
            (sparse["slots"], sparse["active_peak"], sparse["depth_peak"]),
            (41976, 75, 27),
        )
        self.assertEqual((sparse["other_min"], sparse["other_max"]), (229, 242))
        self.assertEqual(sparse["comparison_bound"], 2870392)
        self.assertEqual(checks.hierarchy(64), 8)
        self.assertEqual(checks.hierarchy(65), 24)
        for k, value in dict(
            stack_bytes=587663,
            scc_bytes=638911,
            active_peak=263,
            depth_peak=76,
            bucket_peak=65,
            fresh_bytes=0,
            stack_full=1,
            arms=1,
            id_peak_bytes=4,
            output_bytes=0,
            id_capacity=64,
        ).items():
            self.reject("traces", 0, **{k: value})

    def test_consistency(self):
        for k in ("active_peak", "fill_seeks", "edge_seeks", "bucket_peak"):
            self.reject("traces", -1, **{k: self.data["traces"][-1][k] + 1})
        self.reject("traces", -1, unit=1)
        self.reject("traces", -1, phase="timed")
        self.reject("traces", 0, mode="dense")
        self.reject("traces", 0, component_peak_bytes=1048576)

    def test_controls_and_admission(self):
        idx = next(
            i
            for i, r in enumerate(self.data["calls"])
            if r["case"] == "c1" and r["api"] == "rust"
        )
        self.reject("calls", idx, status="memory_limit", rows=None, bytes=None)
        self.reject("calls", idx, rows=235)
        self.reject("calls", 0, status="memory_limit", rows=None, bytes=None)
        self.reject("calls", -1, rows=0)
        self.reject("calls", 2, status="match", rows=235, bytes=1)

    def test_negative_outcomes(self):
        data = deepcopy(self.data["calls"])
        idx = next(
            i
            for i, r in enumerate(data)
            if r["api"] == "http" and r["status"] == "memory_limit"
        )
        self.reject("calls", idx, failure_http=None)
        self.reject("calls", idx, failure_http=500)
        self.reject("calls", idx, rows=0)
        self.reject("calls", idx, bytes=1)
        self.reject("calls", idx, status="timeout")
        self.reject("calls", 2, failure_http=503)
        self.assertTrue(
            all("native_ns" not in c for c in self.report["cells"] if c["arm"] == "off")
        )
        self.assertTrue(
            all("off" not in (x["arm"], x["denominator"]) for x in self.report["pairs"])
        )

    def test_worker_scope(self):
        self.reject("workers", 0, peak_rss_kib=0)
        self.reject("workers", 1, exit_code=0)
        self.reject("workers", 0, cgroup_peak_bytes=12 * 1024**3 + 1)
        self.reject("workers", 0, resident_pages=0)
        self.assertTrue(
            all(r["higher_blocks"] == 16 for r in self.report["paired_rss"].values())
        )

    def test_hold_back_incomplete_cells(self):
        rows = deepcopy([x for x in self.data["calls"] if x["phase"] == "timed"])
        idx = next(
            i
            for i, r in enumerate(rows)
            if r["arm"] == "dense" and r["api"] == "rust" and r["sample"] == "first"
        )
        rows[idx]["status"] = "memory_limit"
        high = {(api, arm) for api in checks.APIS for arm in checks.ARMS[1:]}
        cells, pairs, _ = metrics.timing(rows, high)
        failed = next(
            c
            for c in cells
            if c["arm"] == "dense" and c["api"] == "rust" and c["sample"] == "first"
        )
        self.assertNotIn("native_ns", failed)
        self.assertEqual(len(pairs), 20)
        self.assertEqual(metrics.timing(rows, set())[1], [])
        self.assertRaises(ValueError, metrics.timing, rows[:-1], high)

    def test_nearest_rank(self):
        d = metrics.distribution(list(range(16, 0, -1)))
        self.assertEqual((d["p50"], d["p95"], d["p99"]), (8, 16, 16))
        self.assertRaises(ValueError, metrics.distribution, [10] * 15)

    def test_losses(self):
        r = metrics.ratio([10] * 15 + [20], [10] * 16)
        self.assertEqual((r["faster"], r["ties"], r["slower"]), (0, 15, 1))
        self.assertEqual((r["worst_block"], r["worst_ratio"]), (16, 2))
        self.assertEqual(r["omit_min"], 1)
        self.assertAlmostEqual(r["geometric_ratio"], 2 ** (1 / 16), places=8)
        self.assertRaises(ValueError, metrics.ratio, [0] * 16, [1] * 16)
        self.assertEqual(sum(c["slower"] for c in self.report["pairs"]), 171)
        key = next(
            r
            for r in self.report["pairs"]
            if (r["api"], r["arm"], r["denominator"], r["sample"], r["field"])
            == ("rust", "sparse", "dense", "repeat", "native_ns")
        )
        self.assertEqual((key["worst_block"], key["slower"]), (7, 6))
        self.assertGreater(key["worst_ratio"], 1.15)
        self.assertLess(key["geometric_ratio"], 1)

    def test_sealed_inputs(self):
        with patch.dict(checks.PINS, calls="x" * 64):
            self.assertRaises(ValueError, checks.read)
        for raw in (b"\x00", b"x\ty\n", b"a\nb"):
            with self.assertRaises(ValueError):
                list(checks.decode("calls", raw))

    def test_reproducible_artifacts(self):
        files = verify.products(self.report)
        self.assertEqual(set(files), verify.GENERATED)
        for name, payload in files.items():
            self.assertEqual((verify.HERE / name).read_bytes(), payload)
            if name.endswith(".svg"):
                root = ElementTree.fromstring(payload)
                self.assertEqual(root.get("role"), "img")
                self.assertFalse(any(tag.tag.endswith("script") for tag in root.iter()))


if __name__ == "__main__":
    unittest.main()
