"""Measure one foreground child. Unix only. No cache eviction or privileged calls."""
import contextlib
import os
from pathlib import Path
import signal
import subprocess
import sys
import threading
import time

from inputs import ARMS, BUILD, pos_magic, sha


def usage(root):
    total = scratch = 0
    for directory, _, files in os.walk(root):
        for name in files:
            file = Path(directory) / name
            try:
                size = file.stat().st_size
            except FileNotFoundError:
                continue
            total += size
            if any(x.startswith(".") for x in file.relative_to(root).parts):
                scratch += size
    return total, scratch


def sample(root, done, data):
    while not done.is_set():
        total, scratch = usage(root)
        data["samples"] += 1
        data["visible_bytes"] = max(data["visible_bytes"], total)
        data["scratch_bytes"] = max(data["scratch_bytes"], scratch)
        done.wait(0.05)


def classify(message):
    lower = message.lower()
    if any(s in lower for s in ("out of memory", "memory allocation of", "cannot allocate memory")):
        return "oom"
    if "timed out" in lower or "timeout" in lower:
        return "timeout"
    return "error"


def run(cmd, prefix, timeout, *, watch=None, env=None):
    """Use wait4 for this child alone. Signal deaths without evidence of OOM are errors."""
    data = {}
    done = threading.Event()
    expired = threading.Event()
    monitor = None
    if watch:
        data.update(visible_bytes=0, scratch_bytes=0, samples=0)
        monitor = threading.Thread(target=sample, args=(watch, done, data))
        monitor.start()
    try:
        with prefix.with_suffix(".out").open("xb") as out, prefix.with_suffix(".err").open("xb") as err:
            start = time.perf_counter_ns()
            child = subprocess.Popen(cmd, stdout=out, stderr=err, start_new_session=True, env=env)

            def stop():
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(child.pid, signal.SIGKILL)
                    expired.set()

            timer = threading.Timer(timeout, stop)
            timer.start()
            try:
                _, status, stats = os.wait4(child.pid, 0)
                elapsed = time.perf_counter_ns() - start
                child.returncode = os.waitstatus_to_exitcode(status)
            finally:
                timer.cancel()
                timer.join()
                if child.returncode is None:
                    stop()
                    child.wait()
    finally:
        done.set()
        if monitor:
            monitor.join()
    message = prefix.with_suffix(".err").read_text(errors="replace")
    state = "timeout" if expired.is_set() else classify(message) if child.returncode else "ok"
    return dict(data, rc=child.returncode, status=state, ns=elapsed, cpu_s=stats.ru_utime + stats.ru_stime,
                peak_rss=stats.ru_maxrss * (1 if sys.platform == "darwin" else 1024))


def reverse_trace(lines):
    """Only numeric accounting from the shared writer can leave the private log."""
    records = [line.split()[1:] for line in lines if line.startswith("pos_reverse ")]
    keys = ("bp", "baseline", "cap", "eligible", "retained", "extra", "donor_removed")
    if len(records) != 1 or len(records[0]) != len(keys):
        return None
    data = {}
    for key, part in zip(keys, records[0]):
        name, _, value = part.partition("=")
        if name != key or not value.isascii() or not value.isdecimal():
            return None
        data[key] = int(value)
    return data


def build(binary, arm, source, directory, log, plan):
    inline, codec = ARMS[arm]
    env = dict(os.environ)
    env.update(BUILD.get(arm, {}))
    if inline:
        env["TL_VALUE_IDS"] = "1" if inline is True else inline
    if codec:
        env["TL_ADAPTIVE"] = codec
    args = [binary, "build-disk", source, directory, "--build-external", "--orders=4",
            f"--parallel-load={plan['threads']}", f"--build-memory-mb={plan['build_mib']}"]
    data = run(args, log / "build", plan["batch_timeout_s"], watch=directory, env=env)
    if data["status"] != "ok":
        return data
    files = {str(f.relative_to(directory)): f.stat().st_size for f in directory.rglob("*") if f.is_file()}
    manifest = directory / "MANIFEST"
    with (directory / "spo").open("rb") as stream:
        index = stream.read(8).decode()
    with (directory / "pos").open("rb") as stream:
        data["pos_magic"] = stream.read(8).decode()
    snapshot = manifest.read_bytes()[:8].decode()
    data.update(files=files, bytes=sum(files.values()), manifest=sha(manifest), index=index, snapshot=snapshot)
    if "TL_POS_REVERSE_BP" in env:
        with (log / "build.err").open() as stream:
            data["reverse"] = reverse_trace(stream)
        if data["reverse"] is None:
            data["status"] = "format_error"
    expected = {"": "RDFIDX05", "all": "RDFIDX06", "stratified": "RDFIDX07"}
    if data["pos_magic"] != pos_magic(arm) or index != expected[codec] or snapshot != ("RDFSNAP8" if inline else "RDFSNAP6"):
        data["status"] = "format_error"
    return data


def rss(pid):
    if sys.platform == "darwin":
        return 1024 * int(subprocess.check_output(["ps", "-o", "rss=", "-p", str(pid)]))
    lines = Path(f"/proc/{pid}/status").read_text().splitlines()
    return 1024 * int(next(x.split()[1] for x in lines if x.startswith("VmRSS:")))
