"""Offline reconstruction and mutation tests for the stopped registration."""

from collections import Counter
from copy import deepcopy
from itertools import permutations, product
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import verify


class Checks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = verify.load()
        cls.report = verify.replay(cls.raw)

    def reject(self, *path, changed):
        alternative = deepcopy(self.raw)
        item = alternative
        for key in path[:-1]:
            item = item[key]
        item[path[-1]] = changed
        with self.assertRaises(ValueError, msg=str(path)):
            verify.replay(alternative)

    def test_seal_and_archive_commitment(self):
        with self.assertRaises(ValueError):
            verify.authenticated(ROOT / "receipts/SHA256SUMS", "0" * 64)
        with self.assertRaises(ValueError):
            verify.authenticated(ROOT / "receipts/cgroup.json", "0" * 64)
        self.assertEqual(self.raw["study"]["archive_sha256"],
                         "015db4bfe998025d2483386bb9f70666f94bd94bf2fc88a5d94a1068a2ddf5a3")

    def test_permutations_leads_neighbors(self):
        for group in ("mini", "counts"):
            rows = [r for r in self.raw["assignments"] if r["cohort"] == group]
            orders = [tuple(r["arm"] for r in rows if int(r["block"]) == i) for i in range(6)]
            self.assertEqual(set(orders), set(permutations("SOR")))
            for u, v in zip(orders[::2], orders[1::2], strict=True):
                self.assertEqual(u[::-1], v)
            edges = Counter((x, y) for row in orders for x, y in zip(row, row[1:]))
            self.assertEqual(edges, {edge: 2 for edge in permutations("SOR", 2)})
            launch = Counter((r["arm"], r["position"], r["first_api"]) for r in rows)
            self.assertEqual(launch, {k: 1 for k in product("SOR", "123", ("embedded", "http"))})

    def test_different_denominators(self):
        sizes = {"mini": 36, "counts": 280}
        strata = Counter()
        active = Counter()
        calls = list(verify.cells(self.raw))
        self.assertEqual(len(calls), 288)
        for row in calls:
            key = (row["cohort"], row["arm"], row["api"], row["startup"], row["sweep"])
            self.assertEqual(row["scheduled"], row["skipped"] + row["blocked"])
            strata[key] += row["scheduled"]
            active["launched"] += row["in_launched_process"] * row["scheduled"]
            active["skipped"] += row["skipped"]
            active["blocked"] += row["blocked"]
        axes = product(sizes, "SOR", ("embedded", "http"), ("cold", "reopen"), ("fresh", "repeat"))
        self.assertEqual(strata, {k: sizes[k[0]] * 6 for k in axes})
        self.assertEqual(active, {"launched": 72, "skipped": 288, "blocked": 45216})
        self.assertEqual(strata.total(), 45504)
        self.assertEqual(self.report["engine_processes"], 1)
        self.assertEqual(self.report["requests_started"], 0)
        self.assertEqual(self.report["verified_answers"], 0)
        self.assertIsNone(self.report["query_metrics"])

    def test_worker_slot_distinction(self):
        self.reject("attempts", 0, "ready", changed="1")
        self.reject("attempts", 0, "active_request", changed="1")
        self.reject("attempts", 0, "worker_timeout", changed="1")
        self.reject("attempts", 0, "request_timeouts", changed="72")
        self.reject("attempts", 0, "completed", changed="1")
        self.reject("attempts", 1, "stage", changed="ready")
        self.reject("attempts", 2, "launched", changed="1")
        self.reject("attempts", 3, "repeat_skipped", changed="0")
        self.reject("attempts", changed=self.raw["attempts"][:-1])

    def test_unregistered_work_never_enters(self):
        self.reject("study", "registered", changed=["mini", "counts", "natural"])
        self.reject("study", "cohorts", "mini", "queries", changed=482)
        self.reject("study", "cohorts", "all", "queries", changed=280)
        self.reject("study", "cohorts", "counts", "forecast", "phases", changed=["cold"])
        self.reject("study", "cohorts", "natural", "forecast", "scheduled", changed=0)
        self.reject("study", "cohorts", "counts", "forecast", "bodies_B", changed=0)
        self.reject("study", "slots", changed=22752)

    def test_stop_and_audit(self):
        self.reject("assignments", 0, "arm", changed="R")
        self.reject("assignments", 1, "status", changed="skipped")
        self.reject("assignments", 3, "first_api", changed="embedded")
        self.reject("assignments", 17, "entered", changed="1")
        self.reject("assignments", 18, "qualified", changed="1")
        self.reject("assignments", changed=self.raw["assignments"][:1])
        self.reject("audit", "cohorts", "mini", "verified", changed=1)
        self.reject("audit", "cohorts", "counts", "statuses", changed={"skipped": 40320})
        self.reject("audit", "total_errors", changed=1)
        self.reject("audit", "aggregate_valid", changed=True)

    def test_kill_distinct_from_counter_pressure(self):
        groups = self.raw["cgroup"]
        first, last = groups["entry"]["memory.events"], groups["after_wait"]["memory.events"]
        self.assertEqual(last["oom"] - first["oom"], 3)
        self.assertEqual(last["oom_kill"] - first["oom_kill"], 1)
        self.assertEqual(last["max"] - first["max"], 702)
        self.assertEqual(last["oom_group_kill"] - first["oom_group_kill"], 0)
        self.assertEqual(self.report["cgroup_peak_bytes"], 12 * 1024**3)
        self.assertEqual(self.report["child_peak_rss_bytes"], 12843577344)
        self.reject("cgroup", "after_wait", "memory.events", "oom_kill", changed=0)
        self.reject("cgroup", "after_wait", "memory.events", "oom_kill", changed=3)
        self.reject("cgroup", "after_wait", "memory.events", "oom_group_kill", changed=1)
        self.reject("cgroup", "child_present", "memory.events", "oom_kill", changed=1)
        self.reject("cgroup", "pre_eviction", "memory.max", changed=16 * 1024**3)
        self.reject("cgroup", "entry", "memory.swap.max", changed=1)
        self.reject("cgroup", "after_wait", "child_present", changed=True)
        self.reject("cgroup", "child_present", "process_count", changed=3)

    def test_child_outcome(self):
        for field, value in (("exit", -15), ("raw_wait_status", 15), ("peak_rss_kib", 1),
                             ("signals_sent", ["SIGKILL"]), ("stderr_bytes", 1),
                             ("timeout", True), ("completed", 1), ("stage", "requests")):
            self.reject("service", "child", field, changed=value)
        self.reject("service", "engine", "mode", changed="offsets")
        self.reject("service", "engine", "statistics_required", changed=False)
        self.reject("service", "controller", "received", changed=[9])
        self.reject("service", "controller", "supervisor_stop", changed="deadline")

    def test_time_order(self):
        self.assertEqual(self.report["launch_through_wait_ns"], 11323587727)
        self.assertEqual(self.report["protected_ns"], 20070799089)
        self.reject("chronology", 11, "offset_ns", changed="1")
        self.reject("chronology", 2, "event", changed="ready")
        self.reject("service", "child", "elapsed_ns", changed=11323587726)
        self.reject("service", "controller", "protected_ns", changed=11323587727)
        self.reject("service", "disk", "minimum_sampled_free_B", changed=0)

    def test_displayed_census_and_pressure(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8").splitlines()
        methods = (ROOT / "METHOD.md").read_text(encoding="utf-8").splitlines()
        for cohort, name in (("mini", "Mini, original SELECT queries"),
                             ("counts", "Counts, transformed single triples")):
            c = self.report["cohorts"][cohort]
            values = [self.raw["study"]["cohorts"][cohort]["queries"], c["planned_workers"],
                      c["observed_workers"], c["planned"], c["statuses"].get("skipped", 0),
                      c["statuses"]["blocked"], c["verified"]]
            self.assertIn("| " + name + " | " + " | ".join(f"{n:,}" for n in values) + " |", readme)
        labels = {"entry": "Entry", "pre_eviction": "Before eviction",
                  "child_present": "Child present", "after_wait": "After wait"}
        for step, name in labels.items():
            group = self.raw["cgroup"][step]
            values = [group["process_count"], group["memory.current"], group["memory.peak"]]
            values.extend(group["memory.events"][k] for k in ("max", "oom", "oom_kill", "oom_group_kill"))
            self.assertIn("| " + name + " | " + " | ".join(f"{n:,}" for n in values) + " |", methods)
        for point in self.raw["chronology"]:
            stamp = f'{int(point["offset_ns"])/1e9:.6f}'
            self.assertTrue(any(stamp in line.split("|")[1] for line in methods if line.startswith("|")))

    def test_file_cold_scope(self):
        initial = Counter()
        for row in self.raw["residency"]:
            initial[row["image"]] += int(row["initial"])
            self.assertEqual(int(row["prelaunch"]), 0)
        self.assertEqual(initial, {"stock": 841387, "compact": 2177322})
        self.reject("residency", 0, "readback", changed="1")
        self.reject("residency", 11, "prelaunch", changed="1")
        self.reject("notifications", 1, "image", changed="compact")
        self.reject("notifications", 6, "mask", changed="32")
        self.reject("notifications", changed=self.raw["notifications"] * 2)
        self.reject("service", "guard", "post_residency", changed=0)
        self.reject("service", "guard", "stats_saved", changed=False)
        self.reject("service", "guard", "accepted_transport", changed=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
