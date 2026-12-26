"""Tiny worker simulations and six-file inventories. No kernel, graph or dataset access."""

from contextlib import contextmanager, redirect_stdout
from copy import deepcopy
import gzip
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from . import paired_thermal_replay as audit
from . import test_gap_pack as fixture
from audit_pack import encoded
from owned_audit import lines
import paired_cases
import paired_thermal as thermal
from prepare import digest, manifest


def page_sample(t, cold, residual=False):
    files = {
        k: dict(bytes=170 if k == "MANIFEST" else 4096, pages=1, resident=int(not cold))
        for k in fixture.STORE
    }
    files["spo"]["resident"] = int(residual or not cold)
    return dict(
        boot="3" * 64, manifest_sha256=fixture.CONFIG["manifest_sha256"],
        start_ns=t, end_ns=t + 10, page_size=4096,
        advise_requested=cold, bytes_after_advice=(4096 if residual else 0) if cold else None,
        files=files, observed_cold=cold and not residual, observed_resident=not cold,
    )


def snapshot(delta=False):
    gauges = dict(current_bytes=1000, peak_bytes=1024, anon_bytes=400, file_bytes=200)
    suffix = "_delta" if delta else ""
    return dict(gauges, **{k + suffix: 0 for k in ("read_bytes", "pgmajfault", "max_events", "oom", "oom_kill")})


def seal(doc):
    hashes = {"receipt.json": digest(encoded(doc["receipt"]))}
    hashes.update({path: digest(lines(doc[key])) for key, path in audit.LEDGERS.items()})
    doc["end"] = dict(timestamp=fixture.CONFIG["timestamp"], inputs_sha256=hashes)
    return doc


def synthetic(root):
    fixture.evidence(root)
    panel = "bindings"
    queries = json.loads((Path(__file__).with_name("paired_cases") / "bindings.json").read_bytes())["query_sha256"]
    keys = list(queries)
    typed = [3, "e" * 64]
    expected = {keys[0]: typed, keys[2]: typed}
    config = manifest([], "subset")
    config.update(fixture.CONFIG)
    config.update(
        format=thermal.FORMAT, panel=panel, phase="timing", repeats=3, startup_timeout_s=60,
        full_manifest_sha256=paired_cases.FULL, case_list_sha256=paired_cases.PINS[panel],
        query_sha256=queries, boot_sha256="3" * 64, kernel_sha256="4" * 64, cgroup_v2=audit.CGROUP.copy(),
        binaries={m: fixture.BIN[b] for m, b in audit.graph.WORKERS.items()},
        crj="paired", dispatch_log=False, requested_anchor="resume", blank_node_check="isolated-v1",
    )
    reference = dict(
        dataset=config["dataset"], source_commit=config["source_commit"], query_sha256=queries,
        hdt_sha256=config["source_hdt_sha256"], graph_variant=config["graph_variant"],
        mapping_sha256=config["mapping_sha256"], answers=expected, blank_node_check="isolated-v1",
    )
    (root / "reference").write_bytes(encoded(reference))
    config["reference_sha256"] = digest(encoded(reference))
    doc = dict(
        receipt=config, source_revision="a" * 40, provenance=audit.graph.evidence(root),
        series=[], samples=[], workers=[],
    )
    for mode in config["binaries"]:
        for n, key in enumerate(keys, 1):
            t = 1000 * (1 + len(doc["series"]))
            identity = dict(case=key, mode=mode, start=n)
            doc["series"].append(dict(
                identity, ready=True, reason="complete", begin_ns=t + 11, startup_end_ns=t + 21, stopped_ns=t + 300,
                before=page_sample(t, True, n == 2), after=page_sample(t + 302, False),
            ))
            doc["workers"].append(dict(
                mode=mode, start=n, worker_exit=-15, reason="complete", controls=audit.CGROUP.copy(),
                ready=snapshot(), final=snapshot(),
            ))
            for i in range(4):
                row = dict(identity, status="ok", wall_ns=12, bytes=100, typed=typed.copy(), cgroup=snapshot(True),
                           reference="match" if key in expected else "unverified")
                row[mode + "_ns"] = 10
                if mode == "ids":
                    row["id_rows"] = 3
                doc["samples"].append(dict(identity, repeat=i, window="warm" if i else "initial", sample=row))
    return seal(doc), expected


def stop(doc, index, reason, first_blocked):
    doc["series"][index]["reason"] = reason
    doc["workers"][index].update(reason=reason, worker_exit=-9)
    for entry in doc["samples"][index * 4 + first_blocked:(index + 1) * 4]:
        del entry["sample"]
        entry.update(window="blocked", cause=reason)


class ThermalReplay(unittest.TestCase):
    def setUp(self):
        store = TemporaryDirectory()
        self.addCleanup(store.cleanup)
        self.root = Path(store.name)
        self.doc, self.bags = synthetic(self.root)
        refs = patch.object(audit.graph, "reference_data", return_value=(self.bags, {}, {}))
        refs.start()
        self.addCleanup(refs.stop)

    def test_collector_and_cli_pack_mismatched_typed_answers(self):
        config = self.doc["receipt"]
        source = {k: config[k] for k in audit.graph.SCHEDULE}
        cases = [SimpleNamespace(key=k, query=b"private", variables=set()) for k in config["query_sha256"]]
        store, out = self.root / "store", self.root / "timings"
        store.mkdir()
        for name in fixture.STORE:
            (store / name).write_bytes(fixture.MANIFEST if name == "MANIFEST" else b"x")
        binary = self.root / "worker"
        binary.write_bytes(b"wdbench-ids")
        boot = self.root / "boot"
        boot.write_bytes(b"private\n")

        class Fake:
            mode = "ids"
            closed = None

            def start(self):
                self.starts += 1

            def ask(self, _):
                body = b'{"head":{"vars":[]},"results":{"bindings":[]}}'
                return dict(status="ok", start=self.starts, wall_ns=12, id_rows=0, ids_ns=10, cgroup=snapshot(True)), body

        @contextmanager
        def connect(mode, _, args, worker_type):
            self.assertIs(worker_type, thermal.SingleStart)
            self.assertNotIn("TRIPLELIGHT_TRACE_PLAN", thermal.worker.worker_env(args))
            process = Fake()
            yield process
            process.closed = "complete"
            with (out / "cgroups.jsonl").open("a") as ledger:
                thermal.write_line(ledger, dict(
                    mode=mode, start=process.starts, reason="complete", worker_exit=-15,
                    controls=audit.CGROUP, ready=snapshot(), final=snapshot(),
                ))

        def pages(_, cold):
            sample = page_sample(time.monotonic_ns(), cold)
            sample.update(end_ns=sample["start_ns"], boot=digest(boot.read_bytes()))
            return sample

        ref = self.root / "reference"
        args = [str(self.root), str(store), str(out), "--case-list", "bindings", "--crj", "paired",
                "--ids", str(binary), "--isolated-bnodes", "--reference", str(ref), "--cgroup-parent", "group"]
        with (
            patch.object(thermal.sys, "platform", "linux"),
            patch.object(thermal.subset.platform, "system", return_value="Linux"),
            patch.object(thermal.subset, "Path", return_value=boot),
            patch.object(thermal.subset, "manifest", side_effect=lambda *_: deepcopy(source)),
            patch.object(thermal.subset, "select", return_value=("bindings", cases)),
            patch.object(thermal.residency, "capture", pages),
            patch.object(thermal.worker, "session", connect),
            patch.object(thermal.run, "Budget", return_value=SimpleNamespace(controls=audit.CGROUP)) as budget,
            redirect_stdout(io.StringIO()),
        ):
            self.assertEqual(thermal.main(args), 1)
            budget.assert_called_once_with(Path("group"), 12_288)
        archive = self.root / "run.gz"
        with redirect_stdout(io.StringIO()):
            self.assertEqual(audit.main(["pack", str(out), str(archive), "--evidence", str(self.root),
                                         "--reference", str(ref)]), 1)
            self.assertEqual(audit.main(["audit", str(archive), "--sha256", digest(archive.read_bytes())]), 1)
        self.assertNotIn(b"private", gzip.decompress(archive.read_bytes()))
        self.assertEqual(audit.check(archive.read_bytes())["modes"]["ids"]["reference"]["mismatch"], 8)

    def test_public_roundtrip_and_residual_pages(self):
        for key, name in audit.LEDGERS.items():
            (self.root / name).write_bytes(lines(self.doc[key]))
        for key in ("receipt", "end"):
            (self.root / (key + ".json")).write_bytes(encoded(self.doc[key]))
        doc = audit.collect(self.root, self.root)
        report = audit.replay(doc, self.root / "reference")
        raw = gzip.compress(encoded(doc), mtime=0)
        self.assertEqual(report, audit.check(raw, digest(raw)))
        self.assertNotIn(b"private", encoded(doc))
        self.assertEqual(report["cross_mode"], {"agree": 12})
        mode = report["modes"]["ids"]
        self.assertEqual(mode["observed_cold"], 2)
        self.assertEqual(mode["windows"], {"initial": 3, "warm": 9})
        self.assertEqual(mode["reference"], {"match": 8, "unverified": 4})
        self.assertEqual(mode["cases"][1]["before_pages"], 1)
        self.assertEqual(mode["cases"][0]["startup_plus_first_wall_ns"], 22)

    def refuse(self, offset):
        entry = self.doc["samples"][offset]
        row = entry["sample"]
        for key in ("typed", "bytes", "id_rows"):
            row.pop(key, None)
        row.update(status="memory_limit", reference="incomplete")
        for later in self.doc["samples"][offset + 1:offset + 4 - entry["repeat"]]:
            later["window"] = "repeat_after_failure"

    def check_conflict(self):
        raw = gzip.compress(encoded(seal(self.doc)), mtime=0)
        archive = self.root / "conflict.gz"
        archive.write_bytes(raw)
        with redirect_stdout(io.StringIO()):
            self.assertEqual(audit.main(["audit", str(archive), "--sha256", digest(raw)]), 1)
        self.assertEqual(archive.read_bytes(), raw)
        report = audit.check(raw)
        self.assertEqual(report["reference_cases"], 2)
        self.assertEqual(report["consistency"]["consistent"], 2)
        self.assertEqual(list(report["consistency"]["conflicts"]), [self.doc["samples"][4]["case"]])
        return report

    def test_unverified_disagreement_after_both_initial_calls_failed(self):
        for offset in (4, 16):
            self.refuse(offset)
            self.doc["samples"][offset + 2]["sample"]["typed"][1] = "1" * 64
        report = self.check_conflict()
        self.assertEqual(report["cross_mode"]["mismatch"], 0)
        for mode in report["modes"].values():
            self.assertEqual(mode["vs_initial"]["mismatch"], 0)
            self.assertEqual(mode["windows"]["repeat_after_failure"], 3)
            self.assertEqual(mode["reference"]["unverified"], 3)

    def test_unequal_successful_answers_in_nonoverlapping_mode_slots(self):
        for offset in (5, 6, 7, 16, 18, 19):
            self.refuse(offset)
        self.doc["samples"][17]["sample"]["typed"][1] = "1" * 64
        report = self.check_conflict()
        self.assertEqual(report["cross_mode"]["incomplete"], 4)
        locations, = report["consistency"]["conflicts"].values()
        self.assertEqual(locations, [[dict(mode="http", repeat=0)], [dict(mode="ids", repeat=1)]])

    def test_blank_count_dispute_with_identical_typed_digest(self):
        self.doc["samples"][17]["sample"]["blank_nodes"] = 1
        report = self.check_conflict()
        self.assertEqual(report["cross_mode"]["mismatch"], 1)
        self.assertEqual(report["modes"]["ids"]["vs_initial"]["mismatch"], 1)

    def test_unobserved_and_single_answers_do_not_establish_consistency(self):
        for offset in (0, 1, 2, 3, 12, 13, 14, 15, 5, 6, 7, 16, 17, 18, 19):
            self.refuse(offset)
        result = audit.replay(seal(self.doc))
        self.assertEqual(result["consistency"], dict(
            assigned=3, no_complete=1, one_complete=1, comparable=1, consistent=1, conflicts={}))

    def test_startup_abort_dead_worker_and_nonfatal_refusal(self):
        doc = self.doc
        stop(doc, 0, "startup_timeout", 0)
        doc["series"][0]["ready"] = False
        doc["workers"][0]["ready"] = None
        stop(doc, 1, "exited_between_requests", 1)
        stop(doc, 2, "client_timeout", 2)
        row = doc["samples"][9]["sample"]
        for key in ("typed", "bytes", "http_ns"):
            del row[key]
        row.update(status="client_timeout", reference="incomplete", aborted=True, worker_exit=None)
        row = doc["samples"][12]["sample"]
        for key in ("typed", "bytes", "id_rows"):
            del row[key]
        row.update(status="memory_limit", reference="incomplete")
        for i in (13, 14, 15):
            doc["samples"][i]["window"] = "repeat_after_failure"
        report = audit.replay(seal(doc))
        self.assertEqual(report["modes"]["http"]["windows"], {"blocked": 9, "initial": 2, "warm": 1})
        self.assertEqual(report["modes"]["ids"]["windows"]["repeat_after_failure"], 3)
        self.assertEqual(report["cross_mode"]["blocked"], 9)
        doc["samples"][13]["window"] = "warm"
        with self.assertRaisesRegex(ValueError, "warm classification"):
            audit.replay(seal(doc))

    def test_mismatch_and_oom_surface(self):
        doc = self.doc
        row = doc["samples"][1]["sample"]
        row["typed"][1] = "0" * 64
        row["reference"] = "mismatch"
        stop(doc, 3, "worker_oom", 1)
        row = doc["samples"][12]["sample"]
        for key in ("typed", "bytes", "ids_ns", "id_rows"):
            del row[key]
        row.update(status="worker_oom", reference="incomplete", aborted=True, worker_exit=-9)
        row["cgroup"]["oom_kill_delta"] = 1
        doc["workers"][3]["final"]["oom_kill"] = 1
        report = audit.replay(seal(doc))
        self.assertEqual(report["modes"]["http"]["vs_initial"]["mismatch"], 1)
        self.assertEqual(report["modes"]["ids"]["statuses"]["worker_oom"], 1)
        doc["workers"][3]["final"]["oom_kill"] = 0
        with self.assertRaisesRegex(ValueError, "OOM"):
            audit.replay(seal(doc))

    def test_tampering_even_after_rehash(self):
        for change in (
            lambda d: d["receipt"].update(boot_sha256="1" * 64),
            lambda d: d["receipt"].update(boot="private"),
            lambda d: d["receipt"].update(phase="diagnostic"),
            lambda d: d["receipt"].update(dispatch_log=True),
            lambda d: d["receipt"]["binaries"].update(ids="0" * 64),
            lambda d: d["receipt"]["query_sha256"].popitem(),
            lambda d: d["series"][0]["before"]["files"].pop("spo"),
            lambda d: d["series"][0]["before"]["files"]["spo"].update(resident=1),
            lambda d: d["series"][0]["after"].update(manifest_sha256="5" * 64),
            lambda d: d["series"][0].update(stopped_ns=1022),
            lambda d: d["workers"][0]["controls"].update({"memory.max": 1 << 30}),
            lambda d: d["workers"][0].update(start=2),
            lambda d: d["samples"][0]["sample"].update(trace={}),
            lambda d: d["samples"][0]["sample"].update(start=2),
            lambda d: d["samples"][0]["sample"].update(reference="unverified"),
            lambda d: d["samples"][0].update(window="warm"),
            lambda d: d["samples"][1].update(repeat=0),
            lambda d: d["samples"].pop(),
        ):
            doc = deepcopy(self.doc)
            change(doc)
            with self.assertRaises(ValueError):
                audit.replay(seal(doc))


class SingleProcess(unittest.TestCase):
    def test_dedicated_store_only(self):
        with TemporaryDirectory() as tmp, patch.object(thermal.sys, "platform", "linux"):
            store = Path(tmp)
            for name in fixture.STORE:
                (store / name).write_bytes(fixture.MANIFEST if name == "MANIFEST" else b"x")
            thermal.check_store(store)
            (store / "extra").touch()
            with self.assertRaisesRegex(ValueError, "only six"):
                thermal.check_store(store)
            (store / "extra").unlink()
            (store / "pos").unlink()
            (store / "pos").hardlink_to(store / "spo")
            with self.assertRaisesRegex(ValueError, "shared store"):
                thermal.check_store(store)

    def test_exit_between_samples_cannot_restart(self):
        obj = thermal.SingleStart.__new__(thermal.SingleStart)
        obj.launched = True
        obj.proc = SimpleNamespace(poll=lambda: 1)
        obj.leaf = True

        def stop(reason):
            self.assertEqual(reason, "exited_between_requests")
            obj.proc = None
            obj.leaf = None

        obj.stop = stop
        with patch.object(thermal.worker.Worker, "start") as start, self.assertRaises(thermal.WorkerLost):
            obj.ask(b"")
        start.assert_not_called()

    def test_registered_launch_preserves_blocked_suffix(self):
        class Fake:
            mode = "ids"
            closed = None

            def start(self):
                self.starts += 1

            def ask(self, _):
                self.closed = "transport_error"
                return dict(start=self.starts, status=self.closed, aborted=True, worker_exit=None, wall_ns=11), None

        @contextmanager
        def connect(*_args, **_kwargs):
            yield Fake()

        args = SimpleNamespace(store=Path("unused"), repeats=3, crj_tape=False)
        case = SimpleNamespace(key="paths/128", query=b"")
        stream = io.StringIO()
        with patch.object(thermal.worker, "session", connect), patch.object(
            thermal.residency, "capture", side_effect=[{"first": True}, {"last": True}]
        ) as capture:
            series, rows = thermal.launch(args, "ids", None, case, 3, {}, stream)
        self.assertEqual([c.args[1] for c in capture.call_args_list], [True, False])
        self.assertEqual(series["reason"], "transport_error")
        self.assertEqual([r["start"] for r in rows], [3])
        self.assertEqual([json.loads(line)["window"] for line in stream.getvalue().splitlines()],
                         ["initial", "blocked", "blocked", "blocked"])


if __name__ == "__main__":
    unittest.main()
