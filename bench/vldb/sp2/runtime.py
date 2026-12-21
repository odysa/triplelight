"""Single-process subjects and append-only receipts on the existing WD protocol."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import sys
import threading
import time
from types import SimpleNamespace

from answers import checked
from prepare import ARCHIVE, digest, queries, require

# Leave the SP² module directory ahead of the sibling WD scripts.
sys.path.insert(1, str(Path(__file__).resolve().parents[1]))
sys.path.insert(1, str(Path(__file__).resolve().parents[1] / "wdbench"))
import storage
from worker import DeadlineExceeded, Worker, deadline, session


@contextmanager
def controls(flags):
    saved = os.environ.copy()
    try:
        for key in list(os.environ):
            if key.startswith(("TL_", "TRIPLELIGHT_")):
                del os.environ[key]
        os.environ.update(flags, RAYON_NUM_THREADS="1")
        yield
    finally:
        os.environ.clear()
        os.environ.update(saved)


def options(count, timeout, **overrides):
    return SimpleNamespace(timeout=timeout, grace=2, expected_triples=count,
                           startup_timeout=60, max_bytes=64 << 20, max_rows=500_000,
                           cache_mb=64, memory_mb=128, **overrides)


class Receipt:
    def __init__(self, scale, output):
        self.graph = json.loads((scale / "manifest.json").read_bytes())
        self.scale = scale
        require(self.graph["upstream"]["sha256"] == ARCHIVE, "wrong benchmark")
        for ext in ("ttl", "nt"):
            require(digest(scale / ("graph." + ext)) == self.graph[ext]["sha256"], "graph changed")
        manifest, self.wire = queries(scale.parent)
        require(manifest == self.graph["upstream"]["queries"], "query changed")
        self.output = output
        output.touch(exist_ok=False)
        self.save("graph", graph=self.graph, machine=platform.machine(), system=platform.system(),
                  release=platform.release(), python=platform.python_version(),
                  boot=sha256(storage.boot_id().encode()).hexdigest(), epoch_ns=time.time_ns())

    def save(self, event, **fields):
        with self.output.open("a") as handle:
            print(json.dumps(dict(event=event, **fields), sort_keys=True, separators=(",", ":")), file=handle)

    def args(self, timeout, **overrides):
        return options(self.graph["triples"], timeout, **overrides)

    def run(self, transport, binary, args, worker_type, schedule, **label):
        with session(transport, binary, args, worker_type) as subject:
            for phase, q in schedule:
                try:
                    result, body = subject.ask(self.wire[q])
                    result = checked(q, result, body)
                except (OSError, RuntimeError, TimeoutError, DeadlineExceeded) as error:
                    subject.stop("startup_failure")
                    result = dict(status="startup_failure", reason=type(error).__name__)
                result.pop("ref_rows", None)
                self.save("attempt", **label, phase=phase, query=q, **result)
        self.save("worker", **label, starts=subject.starts, segments=subject.usage)


class Measured(Worker):
    def __init__(self, *args):
        super().__init__(*args)
        self.usage = []

    def reap(self, proc):
        # Preserve the existing supervisor's alarm and stream cleanup. A worker
        # already reaped by poll() cannot be attributed a peak RSS on this host.
        peak = cpu = None
        if proc.poll() is None:
            proc.terminate()
            try:
                with deadline(3):
                    _, status, usage = os.wait4(proc.pid, 0)
            except DeadlineExceeded:
                proc.kill()
                _, status, usage = os.wait4(proc.pid, 0)
            proc.returncode = os.waitstatus_to_exitcode(status)
            peak = usage.ru_maxrss * (1 if platform.system() == "Darwin" else 1024)
            cpu = usage.ru_utime + usage.ru_stime
        self.usage.append(dict(peak_rss_bytes=peak, cpu_s=cpu, code=proc.returncode))
        super().reap(proc)


class Guarded(Measured):
    """Sample the largest stress arm for spill growth. Brief spikes may escape detection."""
    def ask(self, query):
        done = threading.Event()

        def guard():
            peak = 0
            while not done.wait(0.01):
                peak = max(peak, storage.allocated_bytes(self.scratch))
                if peak > self.args.scratch_limit:
                    proc = self.proc
                    if proc:
                        proc.kill()
                    break
            return peak

        with ThreadPoolExecutor(max_workers=1) as pool:
            task = pool.submit(guard)
            try:
                record, body = super().ask(query)
            finally:
                done.set()
            peak = task.result()
        record["peak_sampled_scratch_bytes"] = peak
        if peak > self.args.scratch_limit:
            self.stop("scratch_limit")
            return dict(record, status="scratch_limit", aborted=True), None
        return record, body
