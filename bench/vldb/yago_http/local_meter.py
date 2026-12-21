"""Peak RSS and CPU by wait4. On-disk and temporary allocations by repeated file snapshots."""

from contextlib import contextmanager
import os
from pathlib import Path
import platform
import shutil
import signal
import stat
import subprocess
import threading
import time

from protocol import require
from worker import deadline, DeadlineExceeded


RESERVE = 15 << 30
ADMISSION = RESERVE + (1536 << 20)
STOP = RESERVE + (512 << 20)


def files(root):
    """Logical and allocated bytes of distinct regular file objects."""
    seen = set()
    total = used = 0
    for path in Path(root).rglob("*"):
        try:
            info = path.lstat()
        except FileNotFoundError:
            continue
        identity = (info.st_dev, info.st_ino)
        if stat.S_ISREG(info.st_mode) and identity not in seen:
            seen.add(identity)
            total += info.st_size
            used += info.st_blocks * 512
    return dict(logical=total, allocated=used, files=len(seen))


class Guard:
    def __init__(self, root, *, continuing=False):
        self.root = root
        self.critical = threading.Event()
        self.stop = threading.Event()
        self.frequency = 0.05
        self.metrics = dict(interval_ms=50, samples=0, free_min=shutil.disk_usage(root).free,
                            logical=0, allocated=0, temporary=0)
        require(self.metrics["free_min"] >= (STOP if continuing else ADMISSION), "insufficient scratch headroom")

    def sample(self):
        info = self.metrics
        info["samples"] += 1
        info["free_min"] = min(info["free_min"], shutil.disk_usage(self.root).free)
        if info["free_min"] < STOP:
            self.critical.set()
        size = files(self.root)
        for field in ("logical", "allocated"):
            info[field] = max(info[field], size[field])
        info["temporary"] = max(info["temporary"], files(self.root / "tmp")["allocated"])

    def monitor(self):
        try:
            while not self.stop.wait(self.frequency):
                self.sample()
        except Exception:
            self.critical.set()

    def check(self):
        require(not self.critical.is_set(), "scratch guard")

    def __enter__(self):
        self.sample()
        self.thread = threading.Thread(target=self.monitor, daemon=True)
        self.thread.start()
        return self

    def __exit__(self, *unused):
        self.stop.set()
        self.thread.join()
        self.sample()


def clean_env(work, flags):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("TL_", "TRIPLELIGHT_"))}
    env.update(flags, RAYON_NUM_THREADS="1", TMPDIR=str(work / "tmp"))
    return env


def reap(proc, stats, block):
    if proc.returncode is not None:
        return True
    pid, status, cost = os.wait4(proc.pid, 0 if block else os.WNOHANG)
    if pid:
        proc.returncode = os.waitstatus_to_exitcode(status)
        stats.update(exit=proc.returncode, peak_rss=cost.ru_maxrss * (1 if platform.system() == "Darwin" else 1024),
                     user_us=round(cost.ru_utime * 1e6), system_us=round(cost.ru_stime * 1e6))
    return pid != 0


def end(proc, stats):
    if reap(proc, stats, False):
        return
    os.killpg(proc.pid, signal.SIGTERM)
    try:
        with deadline(6):
            reap(proc, stats, True)
    except DeadlineExceeded:
        os.killpg(proc.pid, signal.SIGKILL)
        reap(proc, stats, True)
        stats.update(forced=True)


@contextmanager
def measured(command, root, env, log, stats, *, output=None):
    with log.open("xb") as stream:
        start = time.perf_counter_ns()
        proc = subprocess.Popen(command, cwd=root, stdin=subprocess.DEVNULL, env=env,
                                stdout=output or stream, stderr=stream, start_new_session=True)
        try:
            yield proc
        finally:
            end(proc, stats)
            stats["elapsed_ns"] = time.perf_counter_ns() - start


def build(command, root, env, log, stats, guard, *, output=None):
    with measured(command, root, env, log, stats, output=output) as proc:
        until = time.monotonic() + 360
        while not reap(proc, stats, False):
            guard.check()
            if time.monotonic() > until:
                raise TimeoutError("loader timeout")
            time.sleep(.01)
    require(stats["exit"] == 0, "loader failed")
