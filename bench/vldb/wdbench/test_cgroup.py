"""Offline resource accounting tests plus opt-in delegated Linux integration."""
import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import run
import worker
import cgroup_v2 as cg
from test_protocol import Fixture


class Accounting(Fixture):
    def test_requires_an_actual_delegation_and_both_flags(self):
        with self.assertRaises(ValueError):
            cg.Budget(self.root, 32)
        (self.root / "MANIFEST").touch()
        for flag in (["--cgroup-parent", str(self.root)], ["--cgroup-memory-mb", "32"]):
            with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
                run.main([str(self.root)] * 3 + ["--ids", "/bin/false", *flag])

    def test_limits_ancestor_and_missing_controller_fail_closed(self):
        parent = self.root / "unit"
        parent.mkdir()
        (self.root / "cgroup.controllers").write_text("memory")
        (parent / "cgroup.procs").touch()
        (parent / "memory.max").write_text(str(16 << 20))
        with patch.object(cg, "ROOT", self.root.resolve()), patch.object(sys, "platform", "linux"):
            (parent / "cgroup.subtree_control").write_text("io")
            with self.assertRaisesRegex(ValueError, "memory enabled"):
                cg.Budget(parent, 1)
            (parent / "cgroup.subtree_control").write_text("memory")
            with self.assertRaisesRegex(ValueError, "ancestor"):
                cg.Budget(parent, 32)
            budget = cg.Budget(parent, 16)
            # Ordinary filesystems must never receive fabricated controller files.
            with self.assertRaises(FileNotFoundError):
                budget.create()
            self.assertFalse(list(parent.glob("bench-*")))

    def test_snapshot_and_attachment(self):
        def put(name, value):
            (self.root / name).write_text(value)

        put("memory.stat", "anon 123\nfile 200\npgmajfault 2\n")
        put("memory.events", "oom 0\noom_kill 0\nmax 2\n")
        put("memory.max", "256")
        put("memory.peak", "1024")
        put("memory.current", "400")
        put("io.stat", "1:2 rbytes=12 wbytes=20\n3:4 wbytes=22 rbytes=10\n")
        put("cgroup.procs", "")
        leaf = cg.Leaf(self.root, {"memory.max": 256})
        first = leaf.snapshot()
        self.assertEqual((first["read_bytes"], first["anon_bytes"], first["file_bytes"]), (22, 123, 200))
        put("memory.events", "max 5\noom 2\noom_kill 1\n")
        put("memory.stat", "file 210\nanon 100\npgmajfault 8")
        put("io.stat", "1:2 rbytes=122")
        delta = leaf.change(first, leaf.snapshot())
        self.assertEqual(delta, dict(current_bytes=400, peak_bytes=1024, anon_bytes=100, file_bytes=210,
                                     max_events_delta=3, oom_delta=2, oom_kill_delta=1, read_bytes_delta=100,
                                     pgmajfault_delta=6))
        (self.root / "io.stat").unlink()
        put("memory.stat", "file 220\nanon 100")
        optional = leaf.change(first, leaf.snapshot())
        self.assertIsNone(optional["read_bytes_delta"])
        self.assertIsNone(optional["pgmajfault_delta"])
        with self.assertRaisesRegex(RuntimeError, "outside"):
            leaf.snapshot(SimpleNamespace(pid=123, poll=lambda: None))
        child = [sys.executable, "-c", "import os,sys;print(os.getpid(),sys.argv[1])", "$(false) $0"]
        output = subprocess.check_output(leaf.command(child), text=True)
        self.assertEqual(output, (self.root / "cgroup.procs").read_text().strip() + " $(false) $0\n")
        put("memory.max", "max")
        with self.assertRaisesRegex(RuntimeError, "memory.max"):
            leaf.snapshot()


# One synthetic pipe process. The memory probe has an independent guard in
# the child and allocates only in the explicitly requested 64 MiB leaf.
CHILD = '''import os, sys, time
from pathlib import Path
def oom():
    lines = Path("/proc/self/cgroup").read_text().splitlines()
    path = Path("/sys/fs/cgroup" + next(s[3:] for s in lines if s.startswith("0::")))
    if int((path / "memory.max").read_text()) != 64 << 20:
        raise RuntimeError("wrong cap")
    if int((path / "memory.swap.max").read_text()) != 0:
        raise RuntimeError("swap enabled")
    data = bytearray(128 << 20)
    raise RuntimeError("expected worker OOM")
if sys.argv[1] == "startup_failure":
    raise SystemExit(7)
if sys.argv[1] == "startup_oom":
    oom()
if sys.argv[1] == "startup_timeout":
    time.sleep(10)
print("ready 1", flush=True)
for line in sys.stdin:
    if line.strip() == "oom":
        oom()
    if line.strip() == "exit":
        raise SystemExit(1)
    if line.strip() == "hang":
        (Path(os.environ["TRIPLELIGHT_SCRATCH_DIR"]) / "spill").touch()
        if not os.fork():
            time.sleep(10)
            os._exit(1)
        time.sleep(10)
    print("unsupported 1 0 0", flush=True)
'''


class Lifecycle(Fixture):
    def test_timeout_in_http_startup_count_is_a_startup_timeout(self):
        args = SimpleNamespace(timeout=1, grace=.1, startup_timeout=5, expected_triples=1, memory_mb=1,
                               cache_mb=1, store="normal", max_rows=5, max_bytes=5, output=self.root,
                               cgroup=Mock())
        leaf = args.cgroup.create.return_value
        leaf.controls = {}
        leaf.close.return_value = {"oom_kill": 0}
        leaf.command.return_value = [sys.executable, "-c", "import time;time.sleep(10)"]
        with patch.object(worker.socket, "create_connection"), patch.object(worker, "post") as post:
            post.return_value = ({"status": "timeout"}, None)
            with self.assertRaisesRegex(RuntimeError, "startup_timeout"), worker.session("http", "", args) as proc:
                proc.ask(b"unused")
        receipt = json.loads((self.root / "cgroups.jsonl").read_text())
        self.assertEqual(receipt["reason"], "startup_timeout")
        self.assertIsNone(receipt["ready"])

    def test_exit_without_oom_and_late_kill_accounting(self):
        # Force a late event visible only after the failed pipe is reaped.
        leaves = []
        for killed in (0, 1, 0):
            leaf = Mock(controls={})
            leaf.command.side_effect = lambda cmd: cmd
            leaf.snapshot.return_value = {"oom_kill": 0}
            leaf.change.return_value = {}
            leaf.close.return_value = {"oom_kill": killed}
            leaves.append(leaf)
        args = SimpleNamespace(timeout=2, grace=.1, startup_timeout=5, expected_triples=1, memory_mb=1,
                               cache_mb=1, store="normal", max_rows=5, max_bytes=5, output=self.root,
                               cgroup=Mock(create=Mock(side_effect=leaves)))
        binary = self.root / "worker"
        binary.write_text(f"#!{sys.executable}\n" + CHILD)
        binary.chmod(0o700)
        with worker.session("ids", binary, args) as proc:
            for i, status in enumerate(["transport_error", "worker_oom", "unsupported"], 1):
                sample, body = proc.ask(b"exit" if i < 3 else b"ok")
                self.assertEqual((sample["start"], sample["status"]), (i, status))
                self.assertIsNone(body)
        for leaf in leaves:
            leaf.close.assert_called_once()
        receipts = list(map(json.loads, (self.root / "cgroups.jsonl").read_text().splitlines()))
        self.assertEqual([r["reason"] for r in receipts], ["transport_error", "worker_oom", "complete"])


@unittest.skipUnless(os.getenv("WDBENCH_CGROUP_PARENT"), "requires an empty Linux cgroup v2 parent")
class Delegated(Fixture):
    def setUp(self):
        super().setUp()
        self.parent = Path(os.environ["WDBENCH_CGROUP_PARENT"])
        self.existing = set(self.parent.glob("bench-*"))
        self.binary = self.root / "worker"
        self.binary.write_text(f"#!{sys.executable}\n" + CHILD)
        self.binary.chmod(0o700)
        self.args = SimpleNamespace(timeout=5, grace=.1, startup_timeout=5, expected_triples=1,
                                    memory_mb=1, cache_mb=1, store="normal", max_rows=5, max_bytes=5,
                                    output=self.root, cgroup=cg.Budget(self.parent, 64))

    def tearDown(self):
        self.assertEqual(set(self.parent.glob("bench-*")), self.existing)
        super().tearDown()

    def records(self):
        return list(map(json.loads, (self.root / "cgroups.jsonl").read_text().splitlines()))

    def test_startup_failure_timeout_and_oom_are_distinct(self):
        expected = ["startup_failure", "startup_oom", "startup_timeout"]
        for status in expected:
            self.args.store = status
            if status == "startup_timeout":
                self.args.startup_timeout = .25
            with self.assertRaisesRegex(RuntimeError, status), worker.session("ids", self.binary, self.args) as proc:
                proc.ask(b"unused")
        self.assertEqual([r["reason"] for r in self.records()], expected)
        self.assertGreater(self.records()[1]["final"]["oom_kill"], 0)

    def test_oom_timeout_descendants_spills_and_restarts(self):
        with worker.session("ids", self.binary, self.args) as proc:
            for i, (request, status) in enumerate([(b"oom", "worker_oom"), (b"hang", "client_timeout"),
                                                   (b"ok", "unsupported")], 1):
                proc.wall_limit = .3 if request == b"hang" else 5
                sample, data = proc.ask(request)
                self.assertIsNone(data)
                self.assertEqual((sample["start"], sample["status"]), (i, status))
                self.assertGreater(sample["cgroup"]["peak_bytes"], 0)
                if i < 3:
                    self.assertEqual(list(Path(proc.scratch).iterdir()), [])
        records = self.records()
        self.assertEqual([r["reason"] for r in records], ["worker_oom", "client_timeout", "complete"])
        self.assertGreater(records[0]["final"]["oom_kill"], 0)
        for r in records[1:]:
            self.assertEqual(r["final"]["oom_kill"], 0)

    @unittest.skipUnless(os.getenv("WDBENCH_HTTP") and os.getenv("WDBENCH_IDS"), "provide release binaries")
    def test_real_http_and_embedded(self):
        source, store, target = (self.root / key for key in ("tiny.nt", "base", "checked"))
        source.write_text("<urn:a> <urn:p> <urn:b> .\n")
        http, ids = os.environ["WDBENCH_HTTP"], os.environ["WDBENCH_IDS"]
        subprocess.run([http, "build-disk", source, store, "--build-external"],
                       check=True, capture_output=True, timeout=60)
        self.patterns(b"?x1 <urn:p> ?x2", b"<urn:a> <urn:p> ?x1")
        with contextlib.redirect_stdout(io.StringIO()):
            rc = run.main([str(self.root), str(store), str(target), "--http", http, "--ids", ids,
                           "--cache-mb", "16", "--memory-mb", "32", "--fixture-triples", "1",
                           "--cgroup-parent", str(self.parent), "--cgroup-memory-mb", "256", "--require-complete"])
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads((target / "coverage.json").read_text())["all"]["cross_mode.agree"], 2)
        settings = json.loads((target / "receipt.json").read_text())["cgroup_v2"]
        self.assertEqual(settings, {"memory.max": 256 << 20, "memory.swap.max": 0, "memory.oom.group": 1})
        segments = list(map(json.loads, (target / "cgroups.jsonl").read_text().splitlines()))
        self.assertEqual([(x["mode"], x["reason"]) for x in segments], [("http", "complete"), ("ids", "complete")])
        for line in (target / "samples.jsonl").read_text().splitlines():
            sample = json.loads(line)
            self.assertEqual(sample["cgroup"]["oom_kill_delta"], 0)
