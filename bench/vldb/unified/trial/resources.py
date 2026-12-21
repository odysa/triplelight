"""Measure an isolated child. File caching and child RSS are separate observations."""

import hashlib
import mmap
import os
from pathlib import Path
import signal
import subprocess
import sys
import threading
import time


def identity(path):
    with path.open("rb") as stream:
        return {
            "sha256": hashlib.file_digest(stream, "sha256").hexdigest(),
            "bytes": path.stat().st_size,
        }


def cache(files, state):
    """A verified start concerns the input files only, never CPU or device caches."""
    if state == "unknown":
        return {"state": state}
    if sys.platform != "linux" or state not in {"cold", "warm"}:
        raise ValueError("page verification requires Linux and cold or warm")
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    try:
        from layout_trials import resident_pages
    finally:
        del sys.path[0]
    result = []
    for f in files:
        with f.open("rb") as src:
            if state == "cold":
                os.fsync(src.fileno())
                os.posix_fadvise(src.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
            else:
                while src.read(1 << 20):
                    pass
    for f in files:
        n = f.stat().st_size
        with f.open("rb") as src:
            hot = resident_pages(src.fileno()) if n else 0
        pages = (n + mmap.PAGESIZE - 1) // mmap.PAGESIZE
        result.append({"file": f.name, "pages": pages, "resident": hot})
    verified = all(
        x["resident"] == (0 if state == "cold" else x["pages"]) for x in result
    )
    return {"state": state, "pages": result, "verified": verified}


def space(folder):
    used = 0
    for f in folder.rglob("*"):
        try:
            if f.is_file():
                used += f.stat().st_blocks * 512
        except FileNotFoundError:
            continue
    return used


class Temporary:
    """Sample transient allocations without charging persistent image blocks."""

    def __init__(self, path):
        self.path = path
        self.done = threading.Event()
        self.thread = threading.Thread(target=self.sample)
        self.peak = self.count = 0
        self.error = None

    def sample(self):
        try:
            while True:
                self.peak = max(self.peak, space(self.path))
                self.count += 1
                if self.done.wait(0.01):
                    return
        except OSError as error:
            self.error = error

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *_):
        self.done.set()
        self.thread.join()
        if self.error:
            raise self.error


def run(folder, command, options, seconds, *, sample=False):
    scratch = folder / "scratch"
    scratch.mkdir(parents=True)
    env = {
        "PATH": os.environ["PATH"],
        "RAYON_NUM_THREADS": "1",
        "LC_ALL": "C",
        "TMPDIR": str(scratch.resolve()),
        **options,
    }
    expired = threading.Event()

    def timeout():
        try:
            os.killpg(child.pid, signal.SIGKILL)
        except ProcessLookupError:
            return
        expired.set()

    from contextlib import nullcontext

    watcher = Temporary(scratch) if sample else nullcontext()
    with (folder / "stdout").open("xb") as out, (folder / "stderr").open("xb") as err:
        with watcher:
            t0 = time.perf_counter_ns()
            with subprocess.Popen(
                command,
                env=env,
                start_new_session=True,
                stdout=out,
                stderr=err,
            ) as child:
                limit = threading.Timer(seconds, timeout)
                limit.start()
                try:
                    _, status, usage = os.wait4(child.pid, 0)
                    elapsed = time.perf_counter_ns() - t0
                    child.returncode = os.waitstatus_to_exitcode(status)
                finally:
                    limit.cancel()
                    limit.join()
    verdict = "ok" if child.returncode == 0 else "failed"
    return dict(
        status="timeout" if expired.is_set() else verdict,
        exit_code=child.returncode,
        wall_ns=elapsed,
        user_s=usage.ru_utime,
        system_s=usage.ru_stime,
        max_rss_bytes=usage.ru_maxrss * (1 if sys.platform == "darwin" else 1024),
        minor_faults=usage.ru_minflt,
        major_faults=usage.ru_majflt,
        in_blocks=usage.ru_inblock,
        out_blocks=usage.ru_oublock,
        temporary_peak_sampled_bytes=max(watcher.peak, space(scratch))
        if sample
        else None,
        temporary_samples=watcher.count if sample else None,
    )
