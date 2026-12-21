"""One read-only worker and typed, bounded COUNT diagnostics per mode."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading
from types import SimpleNamespace

from budget_report import finish, validate
from factor_scope import require
from prepare import digest
from run import unique_object
from worker import Worker, session

sys.path.insert(1, str(Path(__file__).resolve().parents[1]))
from storage import allocated_bytes, store_files

SOURCE = "6d9af114ea558f78c1e663cc5bab52e0309d45a5"
LOADER = "6970eab1b94a4c56be38da709698a2d6f0930c3f"
LIMITS = dict(timeout=3, grace=2, startup_timeout=60, memory_mb=128,
              cache_mb=64, max_rows=500_000, max_bytes=64 << 20)
SCRATCH = 64 << 20
MODES = ("off", "direct", "exceptions", "auto")
WORK = ("descriptor_bytes", "components", "exceptions", "seeks", "counts", "repeated", "corrections")
MEMORY = ("peak_reserved_bytes", "refusals", "materialized_rows", "flat_rows", "spill_bytes")
TRACE = re.compile(rb"plan_trace strategy=optional-mass patterns=0 in=1 out=1 us=[0-9]+ "
                   rb"descriptor_bytes=([0-9]+) components=([0-9]+) exceptions=([0-9]+) "
                   rb"seeks=([0-9]+) counts=([0-9]+) repeated=([0-9]+) corrections=([0-9]+) outcome=accepted")


def release(folder, name, expected):
    revision = (folder / "revision").read_text().strip()
    require(re.fullmatch("[0-9a-f]{40}", revision) and revision == expected)
    stamps = [line.split() for line in (folder / "checksums").read_text().splitlines()]
    for filename in ("revision", name):
        actual = digest((folder / filename).read_bytes())
        require([h for h, f in stamps if f == filename] == [actual])
    return dict(revision=revision, sha256=actual)


def environment(mode, memory=None):
    require(mode in MODES + ("race", "joined", "follow"))
    env = {k: v for k, v in os.environ.items() if not k.startswith(("TL_", "TRIPLELIGHT_"))}
    env["RAYON_NUM_THREADS"] = "1"
    if memory:
        env["TL_MEMORY_LOG"] = str(memory)
    if mode != "off":
        env.update(TRIPLELIGHT_TRACE_PLAN="1", TL_OPTIONAL_MASS=mode)
    return env


@contextmanager
def build(loader, text):
    stamp = release(loader, "triplelight", LOADER)
    tool = loader / "triplelight"
    with TemporaryDirectory() as tmp:
        nt, store = Path(tmp) / "graph.nt", Path(tmp) / "db"
        nt.write_bytes(text)
        flags = ["--build-external", "--orders=4", "--parallel-load=1", "--build-memory-mb=128"]
        for command in [[tool, "build-disk", nt, store, *flags], [tool, "verify", store]]:
            reply = subprocess.run(command, capture_output=True, timeout=90, env=environment("off"), check=True)
        require(b"snapshot verified" in (reply.stdout + reply.stderr).splitlines())
        files = store_files(store, 4)
        yield store, dict(loader=stamp, graph=digest(text), triples=text.count(b"\n"), files=files)
        require(release(loader, "triplelight", LOADER) == stamp and files == store_files(store, 4))


def expected_document(expected):
    term = dict(type="literal", value=str(expected), datatype="http://www.w3.org/2001/XMLSchema#integer")
    return dict(head=dict(vars=["n"]), results=dict(bindings=[dict(n=term)]))


def typed(body, expected):
    try:
        data = json.loads(body, object_pairs_hook=unique_object)
    except (TypeError, ValueError, UnicodeError):
        return False
    return data == expected_document(expected)


def work(raw):
    lines = [line for line in raw.splitlines() if line.startswith(b"plan_trace strategy=optional-mass ")]
    if not lines:
        return None
    require(len(lines) == 1)
    matched = TRACE.fullmatch(lines[0])
    require(matched)
    return dict(zip(WORK, map(int, matched.groups()), strict=True))


class Trial(Worker):
    """Each restart re-applies the same controls and gets its own ledger."""
    def controls(self):
        return environment(self.args.arm, self.log)

    def start(self):
        self.request = 0
        self.scratch = self.args.folder / f"scratch-{self.starts + 1}"
        self.scratch.mkdir()
        self.log = self.args.folder / f"budget-{self.starts + 1}"
        self.log.touch(exist_ok=False)
        with self.args.trace.open("ab", buffering=0) as handle:
            super().start(environment=self.controls(), stderr=handle)

    def monitored(self, query, pool, observe=None):
        done = threading.Event()

        def guard():
            while not done.wait(0.01):
                if observe:
                    observe(self.proc)
                if allocated_bytes(self.scratch) > SCRATCH:
                    proc = self.proc
                    if proc:
                        proc.kill()
                    return True
            return False

        if self.proc is None:
            try:
                self.start()
            except RuntimeError as error:
                state = "startup_timeout" if "startup_timeout" in str(error) else "startup_failure"
                return dict(status=state, aborted=True), None
        if observe:
            observe(self.proc)
        watcher = pool.submit(guard)
        try:
            reply = self.ask(query)
        finally:
            done.set()
        limited = watcher.result()
        if observe:
            observe(self.proc)
        if limited:
            self.stop("scratch_limit")
            return dict(status="scratch_limit", aborted=True), None
        return reply


def run(binary, store, count, arm, jobs):
    """Return typed and accounting evidence only. No exception text leaves the worker."""
    rows = []
    with TemporaryDirectory() as tmp, ThreadPoolExecutor(max_workers=1) as pool:
        folder = Path(tmp)
        trace = folder / "trace"
        trace.touch()
        args = SimpleNamespace(**LIMITS, store=store, expected_triples=count, arm=arm, folder=folder, trace=trace)
        with session("ids", binary, args, Trial) as worker, trace.open("rb") as attempts:
            for query, expected in jobs:
                reply, body = worker.monitored(query, pool)
                worker.request += 1
                row = dict(query=digest(query), status=reply["status"], plan=work(attempts.read()),
                           start=worker.starts, request=worker.request, aborted=reply.get("aborted", False))
                if reply["status"] == "ok":
                    if reply["id_rows"] != 1 or not typed(body, expected):
                        row["status"] = "mismatch"
                    else:
                        row["typed"] = digest(json.dumps(json.loads(body), sort_keys=True).encode())
                    row["body"] = digest(body)
                rows.append(row)
            if worker.proc is not None:
                finish(worker)
        for start in range(1, worker.starts + 1):
            records = (folder / f"budget-{start}").read_bytes().splitlines()
            batch = [row for row in rows if row["start"] == start]
            require(len(records) == len(batch) or (batch[-1]["aborted"] and len(records) == len(batch) - 1))
            for line, row in zip(records, batch):
                data = json.loads(line, object_pairs_hook=unique_object)
                validate(data, row["request"], LIMITS["memory_mb"])
                row["memory"] = {key: data[key] for key in MEMORY}
    return rows
