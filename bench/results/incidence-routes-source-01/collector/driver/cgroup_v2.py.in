"""One delegated Linux cgroup per process tree. No host-level configuration."""
import os
from pathlib import Path
import sys
import tempfile
import time


ROOT = Path("/sys/fs/cgroup")
COUNTERS = ("read_bytes", "pgmajfault", "max_events", "oom", "oom_kill")


def fields(path):
    return {name: int(value) for name, value in map(str.split, path.read_text().splitlines())}


def reads(path):
    try:
        devices = path.read_text().splitlines()
    except (FileNotFoundError, PermissionError):
        return None
    # One row per device. No rows on a fresh leaf means no reads yet.
    total = 0
    for device in devices:
        values = dict(token.split("=", 1) for token in device.split()[1:])
        if "rbytes" not in values:
            return None
        total += int(values["rbytes"])
    return total


def write(path, value):
    # Never create a regular file in place of a missing controller file.
    fd = os.open(path, os.O_WRONLY)
    try:
        raw = str(value).encode("ascii")
        if os.write(fd, raw) != len(raw):
            raise OSError(f"short write to {path.name}")
    finally:
        os.close(fd)


class Budget:
    """A delegated, process-free parent with memory already enabled for children."""

    def __init__(self, parent, memory_mb):
        self.parent = Path(parent).resolve(strict=True)
        if (sys.platform != "linux" or ROOT not in self.parent.parents
                or not (ROOT / "cgroup.controllers").is_file()
                or self.parent.stat().st_dev != ROOT.stat().st_dev):
            raise ValueError("expected a delegated cgroup v2 directory below /sys/fs/cgroup")
        if ((self.parent / "cgroup.procs").read_text().strip()
                or "memory" not in (self.parent / "cgroup.subtree_control").read_text().split()):
            raise ValueError("parent needs no direct processes and memory enabled for children")
        if memory_mb < 1:
            raise ValueError("expected a positive cgroup budget in MiB")
        limit = memory_mb << 20
        for ancestor in (self.parent, *self.parent.parents):
            if ancestor == ROOT:
                break
            maximum = (ancestor / "memory.max").read_text().strip()
            if maximum != "max" and int(maximum) < limit:
                raise ValueError("an ancestor memory.max is lower than the requested budget")
        self.controls = {"memory.max": limit, "memory.swap.max": 0, "memory.oom.group": 1}

    def create(self):
        path = Path(tempfile.mkdtemp(prefix="bench-", dir=self.parent))
        try:
            for key, value in self.controls.items():
                write(path / key, value)
            # Validate cleanup privileges before launching a process.
            os.close(os.open(path / "cgroup.kill", os.O_WRONLY))
            leaf = Leaf(path, self.controls)
            leaf.snapshot()
            return leaf
        except BaseException:
            path.rmdir()
            raise


class Leaf:
    """Wrap a Popen argv before spawn, snapshot outside timing, close after reap."""

    def __init__(self, path, controls):
        self.path = path
        self.controls = controls

    def command(self, argv):
        # The shell replaces itself, keeping its PID. No target instruction can
        # run before migration succeeds, and no arguments become shell source.
        attach = 'printf "%s\\n" "$$" > "$1" || exit 1; shift; exec "$@"'
        return ["/bin/sh", "-c", attach, "cgroup-enter", self.path / "cgroup.procs", *argv]

    def snapshot(self, process=None):
        if (process is not None and str(process.pid) not in (self.path / "cgroup.procs").read_text().split()
                and process.poll() is None):
            raise RuntimeError("worker outside its cgroup")
        for key, value in self.controls.items():
            if (self.path / key).read_text().strip() != str(value):
                raise RuntimeError(f"cgroup {key} differs from requested value")
        stat = fields(self.path / "memory.stat")
        events = fields(self.path / "memory.events")
        return dict(current_bytes=int((self.path / "memory.current").read_text()),
                    peak_bytes=int((self.path / "memory.peak").read_text()),
                    anon_bytes=stat["anon"], file_bytes=stat["file"],
                    pgmajfault=stat.get("pgmajfault"), read_bytes=reads(self.path / "io.stat"),
                    max_events=events["max"], oom=events["oom"], oom_kill=events["oom_kill"])

    @staticmethod
    def change(before, after):
        # peak_bytes is a worker-lifetime high-water mark. Gauges are observed
        # after the request. Only monotonic counters have per-request deltas.
        result = {k: v for k, v in after.items() if k not in COUNTERS}
        for key in COUNTERS:
            a, b = before[key], after[key]
            result[key + "_delta"] = b - a if a is not None and b is not None and b >= a else None
        return result

    def close(self):
        if fields(self.path / "cgroup.events")["populated"]:
            write(self.path / "cgroup.kill", 1)
            end = time.monotonic() + 3
            while fields(self.path / "cgroup.events")["populated"]:
                if time.monotonic() >= end:
                    raise RuntimeError(f"cgroup still populated after kill: {self.path}")
                time.sleep(0.05)
        try:
            return self.snapshot()
        finally:
            self.path.rmdir()
