"""Boundary and rejection tests. They use public observations only."""

from collections import Counter
from copy import deepcopy
from itertools import permutations
from pathlib import Path
import sys
from statistics import geometric_mean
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
            (236, 156, 172),
        )
        self.assertEqual(len(self.report["controls"]), 24)
        for api in checks.APIS:
            group = [c for c in self.data["calls"] if c["api"] == api]
            self.assertEqual(
                Counter(c["status"] for c in group), {"match": 78, "memory_limit": 40}
            )
            for arm in checks.ENABLED:
                self.assertEqual(
                    len(self.report["confirmation"][api + "_" + arm]["direct"]), 12
                )
        self.assertEqual(len(self.report["physical"]), 68)
        active = [p["changes"] for p in self.report["service_pairs"] if "changes" in p]
        self.assertEqual(len(active), 34)
        self.assertTrue(
            all(c["physical_total"] == c["edge_seeks"] == -374 for c in active)
        )
        self.assertEqual(
            Counter(c["component_peak_bytes"] for c in active),
            {0: 34},
        )

    def test_balance_by_interface(self):
        jobs = [r for r in checks.schedule() if r["phase"] == "timed"]
        sides = []
        for api in checks.APIS:
            blocks = [
                [j["arm"] for j in jobs if j["api"] == api and j["block"] == i]
                for i in range(1, 9)
            ]
            self.assertTrue(
                all(
                    Counter(pos) == Counter(checks.ARMS * 2)
                    for pos in zip(*blocks, strict=True)
                )
            )
            adj = Counter((x, y) for row in blocks for x, y in zip(row, row[1:]))
            self.assertEqual(adj, {p: 2 for p in permutations(checks.ARMS, 2)})
            sides.append(blocks)
        self.assertEqual(sides[0], [r[::-1] for r in sides[1]])
        self.assertEqual([jobs[8 * i]["api"] for i in range(8)], list(checks.APIS) * 4)

    def test_schedule_tampering(self):
        for name in ("traces", "calls", "workers", "phases"):
            data = deepcopy(self.data)
            data[name].pop()
            self.assertRaises(ValueError, metrics.summary, data)
        self.reject("calls", 60, block=2)
        self.reject("calls", 61, sample="first")
        self.reject("calls", -1, phase="pilot")
        self.reject("workers", -1, unit=1)
        self.reject("phases", 2, audit_exit=0)

    def test_clock_tampering(self):
        self.reject("calls", 0, native_ns=0)
        self.reject("calls", 1, wall_ns=1)
        self.reject("calls", 2, native_ns=63_000_000_000)
        self.reject("calls", 3, wall_ns=63_000_000_001)
        self.reject("workers", 1, ready_ns=301_000_000_000)

    def test_layout_independence(self):
        traces = self.data["traces"]
        self.assertEqual({p["mode"] for p in traces}, {"sparse"})
        self.assertEqual(
            {k: v for k, v in traces[0].items() if k not in ("unit", "edge_seeks")},
            {k: v for k, v in traces[1].items() if k not in ("unit", "edge_seeks")},
        )
        self.reject("calls", 0, arm="age_minima")
        self.reject("traces", 1, edge_seeks=traces[0]["edge_seeks"])
        self.reject(
            "traces",
            1,
            scc_bytes=638910,
            stack_bytes=587664,
            component_peak_bytes=1048334,
        )
        self.reject(
            "traces", 1, stack_bytes=25225, scc_bytes=82085, component_peak_bytes=491509
        )
        self.reject("traces", 1, domain_complete=0)
        self.reject("traces", 1, decision="declined", rows=0)
        self.reject("traces", 1, count_seeks=1)
        self.reject("traces", 1, output_bytes=0)

    def test_rounded_charge_inverse(self):
        def brute(cap, a):
            words = 0
            size = cap
            while True:
                size = (size - 1) // 64 + 1
                words += size
                if size == 1:
                    break
            pages = len(range(0, cap, 512))
            occupied = len(range(0, a, 512))
            return 16 * words + 24 * pages + 8 * min(cap, 512 * occupied)

        for active in (1, 64, 75, 512, 513, 1025):
            for budget in (1000, 4200, 7000, 10000):
                plausible = {}
                for cap in range(active, 1027):
                    charge = brute(cap, active)
                    if brute(cap, cap) <= budget:
                        plausible.setdefault(charge, []).append(cap)
                for charge, values in plausible.items():
                    a, b = checks.bounds(1026, active, charge, budget)
                    self.assertEqual(values, list(range(a, b + 1)))
                self.assertRaises(ValueError, checks.bounds, 1026, active, 101, budget)
        self.assertEqual(
            checks.bounds(1026, 1, brute(1026, 1), brute(1025, 1025)), (1025, 1025)
        )
        self.assertRaises(
            ValueError, checks.bounds, 1026, 1, brute(1026, 1), brute(1025, 1025) - 1
        )
        self.assertEqual(checks.bounds(179616, 75, 25224, 582292), (70081, 70144))
        self.assertEqual(checks.bounds(179616, 75, 58152, 2**30), (179585, 179616))
        self.assertRaises(ValueError, checks.bounds, 10, 11, 0, 0)

    def test_confirmation_balance(self):
        for api in checks.APIS:
            jobs = [
                j
                for j in checks.schedule()
                if j["phase"] == "confirm" and j["api"] == api
            ]
            a, b = checks.ENABLED if api == "rust" else checks.ENABLED[::-1]
            self.assertEqual([j["arm"] for j in jobs], [a, b, b, a, b, a, a, b] * 3)

    def test_membership(self):
        sparse = self.report["physical"][0]["sparse"]
        self.assertEqual(
            (checks.hierarchy(checks.N), sparse["fixed_bytes"]), (22816, 56860)
        )
        self.assertEqual(
            (sparse["paid_slot_count"], sparse["active_peak"], sparse["depth_peak"]),
            (512, 75, 27),
        )
        self.assertEqual((sparse["other_min"], sparse["other_max"]), (0, 516))
        self.assertEqual(sparse["comparison_bound"], 2870392)
        self.assertEqual(
            self.report["physical"][1]["sparse"]["comparison_bound"], 10043616
        )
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
        self.reject("calls", 6, status="match", rows=235, bytes=1)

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
            all(
                "native_ns" not in c
                for c in self.report["cells"]
                if c["arm"] not in checks.ENABLED
            )
        )
        self.assertTrue(
            all(
                (x["arm"], x["denominator"]) == ("age_minima", "paged")
                for x in self.report["pairs"]
            )
        )

    def test_worker_scope(self):
        self.reject("workers", 0, peak_rss_kib=0)
        self.reject("workers", 2, exit_code=0)
        self.reject("workers", 0, cgroup_peak_bytes=12 * 1024**3 + 1)
        self.reject("workers", 0, resident_pages=0)
        service = self.report["service_pairs"]
        self.assertEqual(sum(x["rss_delta_kib"] < 0 for x in service), 29)
        self.assertEqual(sum(x["cgroup_delta_bytes"] < 0 for x in service), 28)
        self.assertEqual(sum("changes" not in x for x in service), 16)

    def test_gate_separation(self):
        controls = self.report["controls"]
        targets = self.report["target"]
        cell = "rust_age_minima"
        for budget in (1, 1024):
            altered = deepcopy(targets)
            (witness,) = [
                r
                for r in altered
                if r["phase"] == "diagnostic"
                and r["budget_mib"] == budget
                and r["api"] + "_" + r["arm"] == cell
            ]
            witness.update(direct=False, status="memory_limit")
            for test in (1, 1024):
                observed = metrics.diagnosis(controls, altered, test)
                self.assertEqual(observed[cell]["eligible"], budget != test)
        diagnosis_only = [r for r in targets if r["phase"] == "diagnostic"]
        self.assertEqual(
            metrics.diagnosis(controls, diagnosis_only, 1024),
            self.report["timed_attribution"],
        )
        control_failure = deepcopy(controls)
        next(r for r in control_failure if r["api"] + "_" + r["arm"] == cell)[
            "status"
        ] = "timeout"
        for budget in (1, 1024):
            self.assertFalse(
                metrics.diagnosis(control_failure, targets, budget)[cell]["eligible"]
            )
            self.assertTrue(
                metrics.diagnosis(control_failure, targets, budget)["rust_paged"][
                    "eligible"
                ]
            )

    def test_hold_back_incomplete_cells(self):
        rows = deepcopy([x for x in self.data["calls"] if x["phase"] == "timed"])
        idx = next(
            i
            for i, r in enumerate(rows)
            if r["arm"] == "age_minima"
            and r["api"] == "rust"
            and r["sample"] == "first"
        )
        rows[idx]["status"] = "memory_limit"
        high = {(api, arm) for api in checks.APIS for arm in checks.ENABLED}
        cells, pairs, _ = metrics.timing(rows, high)
        failed = next(
            c
            for c in cells
            if c["arm"] == "age_minima"
            and c["api"] == "rust"
            and c["sample"] == "first"
        )
        self.assertNotIn("native_ns", failed)
        self.assertEqual(len(pairs), 6)
        self.assertEqual(metrics.timing(rows, set())[1], [])
        self.assertRaises(ValueError, metrics.timing, rows[:-1], high)

    def test_nearest_rank(self):
        d = metrics.distribution(list(range(8, 0, -1)))
        self.assertEqual((d["p50"], d["p95"], d["p99"]), (4, 8, 8))
        self.assertRaises(ValueError, metrics.distribution, [10] * 7)

    def test_losses(self):
        r = metrics.ratio([10] * 7 + [20], [10] * 8)
        self.assertEqual((r["faster"], r["ties"], r["slower"]), (0, 7, 1))
        self.assertEqual((r["worst_block"], r["worst_ratio"]), (8, 2))
        self.assertEqual(r["omit_min"], 1)
        self.assertAlmostEqual(r["geometric_ratio"], 2 ** (1 / 8), places=8)
        self.assertRaises(ValueError, metrics.ratio, [0] * 8, [1] * 8)
        self.assertRaises(ValueError, metrics.ratio, [1] * 8, [1] * 8, [True] * 8)
        self.assertEqual(sum(c["slower"] for c in self.report["pairs"]), 42)
        key = next(
            r
            for r in self.report["pairs"]
            if (r["api"], r["sample"], r["field"]) == ("rust", "repeat", "native_ns")
        )
        self.assertEqual((key["worst_block"], key["slower"]), (1, 6))
        self.assertAlmostEqual(key["worst_ratio"], 1.11444274)
        for p in self.report["pairs"]:
            sensitive = (p["api"], p["sample"]) in (
                ("rust", "first"),
                ("http", "repeat"),
            )
            self.assertEqual(p["omit_min"] < 1 < p["omit_max"], sensitive)
            self.assertGreater(p["slower"], 0)
            if not sensitive:
                self.assertGreater(p["omit_min"], 1)

    def test_omitted_mirrors(self):
        for row in self.report["pairs"]:
            series = row["block_ratios"]
            expected = [
                geometric_mean(series[:i] + series[i + 2 :]) for i in range(0, 8, 2)
            ]
            for actual, value in zip(row["omit_mirrors"], expected, strict=True):
                self.assertAlmostEqual(actual, value, places=8)
            self.assertEqual(
                min(expected) < 1 < max(expected),
                (row["api"], row["sample"]) == ("rust", "first"),
            )

    def test_readme_table(self):
        page = (verify.HERE / "README.md").read_text("utf-8")
        for row in self.report["pairs"]:
            if row["field"] != "native_ns":
                continue
            api = "Rust" if row["api"] == "rust" else "HTTP"
            self.assertIn(
                f"| {api} {row['sample']} | {row['geometric_ratio']:.4f} | {row['slower']}/8 | {row['worst_ratio']:.4f} | {row['omit_min']:.4f}–{row['omit_max']:.4f} |",
                page,
            )
        for pin in (
            *verify.PATCHES.values(),
            verify.IDENTITY,
            checks.HDT,
            checks.TYPED,
            checks.BASE,
            checks.ARCHIVE,
        ):
            self.assertIn(pin, page)

    def test_source_pin(self):
        self.assertRaises(
            ValueError, verify.pinned, verify.HERE / "checks.py", "0" * 64
        )
        self.assertRaises(
            ValueError, verify.optional_archive, verify.HERE / "README.md"
        )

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
