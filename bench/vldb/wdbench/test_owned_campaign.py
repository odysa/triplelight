"""Invented resource and timing fixtures. No live data or benchmark claims."""
from contextlib import contextmanager, redirect_stdout
from copy import deepcopy
import io
import gzip
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import owned_audit as receipt
import owned_bench as driver
import owned_protocol as protocol
import owned_report as report
from prepare import digest


def seal(job):
    files = {"manifest.json": protocol.encoded(job["manifest"]),
             "samples.jsonl": receipt.lines(job["samples"])}
    for index, w in enumerate(job["workers"]):
        files[f"worker-{index}/cgroups.jsonl"] = receipt.lines(w["cgroups"])
        if "residency" in w:
            files[f"worker-{index}/residency.json"] = protocol.encoded(w["residency"])
    job["complete"]["sha256"] = {k: digest(v) for k, v in files.items()}
    files["complete.json"] = protocol.encoded(job["complete"])
    return files


def fixture(mode="owned", suite="cold125", time=1):
    d = protocol.Design(suite, mode, "mirror")
    checked, _ = protocol.anchor_inputs()
    m = d.contract({k: checked["query_sha256"][k] for k in d.keys()})
    m.update(revision="0" * 40, driver="1" * 40, binary_sha256=digest(mode.encode()),
             boot_sha256="3" * 64, kernel="test", machine="test", started_ns=time)
    counters = dict.fromkeys(receipt.COUNTERS | receipt.GAUGES, 0)
    counters["peak_bytes"] = 500
    job = dict(manifest=m, samples=[], workers=[], complete=dict(ended_ns=time + 100_000, elapsed_ns=99_999))
    for i, arm in enumerate(m["schedule"]):
        leaf = dict(mode=mode, start=1, reason="complete", controls=protocol.CGROUP.copy(),
                    worker_exit=-15, ready=counters.copy(), final=counters.copy())
        worker = dict(cgroups=[leaf])
        if suite in protocol.CACHE:
            worker["residency"] = [4096, 0]
        job["workers"].append(worker)
        first = True
        for key in m["query_sha256"]:
            for rep in range(m["repeats"]):
                answer = checked["answers"][key].copy()
                r = dict(case=key, index=i, arm=arm, repeat=rep, start=1, status="ok",
                         wall_ns=100, bytes=32, typed=answer, origins=["hdt"], reference="match",
                         cgroup=driver.ObservedLeaf.change(counters, counters))
                if first:
                    r["startup_ns"] = 10
                    first = False
                if mode != "http":
                    r["id_rows" if mode == "ids" else "owned_rows"] = answer[0]
                r[mode + "_ns"] = 80 if arm == "base" else 40
                job["samples"].append(r)
    seal(job)
    return job


class Campaign(unittest.TestCase):
    def test_frozen_contracts_and_independent_coverage(self):
        anchors, cohort = protocol.anchor_inputs()
        self.assertEqual(len(anchors["answers"]), 16)
        self.assertEqual(len(cohort), 15)
        self.assertEqual(len(protocol.reference("gate")), 13)
        self.assertEqual(len(protocol.reference("full")), 1065)
        for suite, size in (("gate", 30), ("full", 2658)):
            self.assertEqual(len(protocol.Design(suite, "ids", "base").keys()), size)
            with self.assertRaises(ValueError):
                protocol.Design(suite, "owned", "mirror")
        with self.assertRaises(ValueError):
            protocol.Design("cohort", "http", "base")
        self.assertEqual(fixture(suite="cohort")["manifest"]["limits"]["max_rows"], 1_000_000)
        self.assertEqual(fixture()["manifest"]["limits"]["max_rows"], 100_000)

    def test_mirror_comparison_and_same_process_pair(self):
        jobs = [receipt.audit(fixture(mode=mode, time=1 + n * 200_000)) for n, mode in enumerate(protocol.BINARY)]
        r = report.analyze(reversed(jobs))
        self.assertEqual(len(r["interface_pairs"]), 12)
        self.assertEqual(r["inconsistent_ids"], [])
        for pairs in r["interface_pairs"].values():
            self.assertEqual((pairs["equal"], pairs["complete"], pairs["paired"]), (4, 4, 4))
        for pairs in r["policy_pairs"].values():
            self.assertEqual(pairs["base_over_integrated"], 2)
            self.assertEqual([b["single_launch"] for b in pairs["blocks"]], [[2] * 4] * 2)
        s = r["jobs"]["cold125/owned/mirror"]
        self.assertEqual(s["cache"]["base/repeat_no_reads"]["attempts"], 4)
        self.assertEqual(s["locality"]["base"]["first_over_repeat"], 1)
        self.assertEqual(s["arms"]["base"]["complete_clock_ns"], {"p50": 80, "p95": 80, "p99": 80})

    def test_public_roundtrip_and_raw_seals(self):
        j = receipt.audit(fixture("http", "cohort"))
        with TemporaryDirectory() as temp:
            path = Path(temp)
            for name, data in seal(j).items():
                (path / name).parent.mkdir(exist_ok=True)
                (path / name).write_bytes(data)
            self.assertEqual(receipt.load(path), j)
            (path / "samples.jsonl").write_bytes(b"")
            with self.assertRaisesRegex(ValueError, "changed files"):
                receipt.read(path)
            packed = path / "trial.json.gz"
            packed.write_bytes(gzip.compress(protocol.encoded(j), mtime=0))
            self.assertEqual(receipt.load(packed), j)

    def test_reject_resealed_corruption(self):
        for field, value in (("index", True), ("start", 2), ("repeat", 1), ("origins", []),
                             ("ids_ns", 1), ("owned_ns", 101), ("owned_rows", 7), ("bytes", 0),
                             ("private", "text"), ("reference", "unverified"), ("status", "memory_limit")):
            with self.subTest(field=field):
                j = fixture()
                j["samples"][0][field] = value
                seal(j)
                with self.assertRaises(ValueError):
                    receipt.audit(j)
        for target, key, value in ((("manifest", "limits"), "timeout", 61),
                                   (("manifest", "query_sha256"), "c2rpqs/125", "1" * 64),
                                   (("manifest", "settings"), "base", {}),
                                   (("workers", 0, "cgroups", 0, "controls"), "memory.max", 1),
                                   (("workers", 0, "cgroups", 0, "final"), "peak_bytes", 99),
                                   (("workers", 0), "residency", [0, 100])):
            with self.subTest(target=target, key=key):
                j = deepcopy(fixture())
                part = j
                for name in target:
                    part = part[name]
                part[key] = value
                seal(j)
                with self.assertRaises(ValueError):
                    receipt.audit(j)

    def test_unequal_bags_remain_visible(self):
        j = fixture()
        first = j["samples"][0]
        first["typed"][1] = "7" * 64
        first["reference"] = "mismatch"
        seal(j)
        checks = report.analyze([receipt.audit(j)])
        self.assertEqual(checks["inconsistent_ids"], [first["case"]])
        self.assertEqual(len(checks["failed_checks"]), 1)
        pairs = checks["policy_pairs"]["cold125/0/owned"]
        self.assertIsNone(pairs["base_over_integrated"])
        self.assertEqual(len(pairs["mismatches"]), 1)

    def test_aborted_then_restarted_is_no_cache_pair(self):
        j = fixture()
        first, second = j["samples"][:2]
        for k in ("typed", "owned_rows", "owned_ns", "bytes"):
            del first[k]
        first.update(status="client_timeout", reference="incomplete", aborted=True, worker_exit=None)
        second.update(start=2, startup_ns=9)
        workers = j["workers"][0]["cgroups"]
        workers.append(dict(workers[0], start=2))
        workers[0]["reason"] = "client_timeout"
        seal(j)
        checks = report.analyze([receipt.audit(j)])
        self.assertEqual(checks["jobs"]["cold125/owned/mirror"]["cache"]["base/unpaired"]["attempts"], 1)
        self.assertEqual(checks["policy_pairs"]["cold125/0/owned"]["statuses"]["client_timeout->ok"], 1)
        self.assertEqual(checks["policy_pairs"]["cold125/0/owned"]["common_ids"], 0)
        self.assertEqual(checks["policy_pairs"]["cold125/1/owned"]["common_ids"], 1)

    def test_cache_state_requires_io_and_residency(self):
        j = fixture()
        j["samples"][1]["cgroup"]["read_bytes_delta"] = None
        j["workers"][1]["residency"] = [16384, 1024, 1024]
        seal(j)
        totals = report.summarize(receipt.audit(j))
        self.assertEqual(len(totals["locality"]["base"]["pairs"]), 3)
        self.assertEqual(len(totals["locality"]["integrated"]["pairs"]), 3)
        states = totals["cache"]
        self.assertEqual(states["base/repeat_other"]["attempts"], 1)
        self.assertEqual(states["base/repeat_other"]["counters"]["read_bytes"]["missing"], 1)
        self.assertEqual(states["integrated/residual"]["attempts"], 2)

    def test_worker_pins_and_nonoverlap(self):
        j = fixture()
        for key in ("boot_sha256", "driver", "revision"):
            other = fixture("ids", time=200_000)
            other["manifest"][key] = "4" * len(other["manifest"][key])
            with self.assertRaises(ValueError):
                report.analyze([j, other])
        with self.assertRaises(ValueError):
            report.analyze([j, fixture("ids")])
        with self.assertRaises(ValueError):
            report.analyze([j, fixture(time=200_000)])

    def test_controller_journals_failed_exchanges_and_accounts_workers(self):
        job = fixture()
        m = job["manifest"]
        contract = {k: v for k, v in m.items() if k not in receipt.IDENTITY}
        machine = {k: m[k] for k in receipt.IDENTITY - {"started_ns"}}
        key = next(iter(contract["query_sha256"]))
        case = SimpleNamespace(key=key, query=b"fixture")
        answers = protocol.Design("cold125", "owned", "mirror").questions(contract["query_sha256"])

        @contextmanager
        def isolated(mode, binary, settings, worker_type):
            asked = []

            def query(_):
                sample = dict(start=1, status="memory_limit", wall_ns=2, owned_ns=1,
                              cgroup=job["samples"][0]["cgroup"])
                if not asked:
                    sample["startup_ns"] = 1
                asked.append(True)
                return sample, None

            yield SimpleNamespace(ask=query)
            (settings.output / "cgroups.jsonl").write_bytes(receipt.lines(job["workers"][0]["cgroups"]))

        with (
            TemporaryDirectory() as temp,
            redirect_stdout(io.StringIO()),
            patch.object(driver, "controls", return_value=machine),
            patch.object(driver, "assignments", return_value=(contract, [case], answers)),
            patch.object(driver, "ObservedBudget", return_value=SimpleNamespace(controls=protocol.CGROUP)),
            patch.object(driver, "evict", return_value=0),
            patch.object(driver, "session", isolated),
        ):
            args = SimpleNamespace(suite="cold125", mode="owned", policy="mirror", store=None, source=None,
                                   cgroup_parent=None, binary="unused", output=Path(temp) / "run")
            driver.run(args)
            data = receipt.read(args.output)
            self.assertEqual(len(data["samples"]), 16)
            self.assertTrue(all(row["reference"] == "incomplete" for row in data["samples"]))
            with self.assertRaises(FileExistsError):
                driver.run(args)

    def test_kernel_measurements_are_explicit(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "io.stat"
            self.assertIsNone(driver.written(path))
            path.write_text("8:1 rbytes=900 wbytes=100\n8:2 wbytes=200\n")
            self.assertEqual(driver.written(path), 300)
            path.write_text("8:1 rbytes=900\n")
            self.assertIsNone(driver.written(path))
        self.assertEqual(driver.memory(None), (None, None))
        self.assertEqual(driver.memory(SimpleNamespace(pid=2**62)), (None, None))


if __name__ == "__main__":
    unittest.main()
