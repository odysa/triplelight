"""Account for a single local JVM, including startup, first queries, interruption and exit."""
import os
from pathlib import Path
import platform
import subprocess
import tempfile
import time

from .register import LIMITS
from ...cardinality import java
from ...cardinality.capture import canonical
from audit_pack import require
from prepare import digest


def disk():
    values = os.statvfs(Path.cwd())
    return values.f_bavail * values.f_frsize // 1024


def space():
    require(disk() > LIMITS["minimum_free_kib"], "insufficient disk reserve")


class Meter:
    def __init__(self, folder, stop):
        self.origin = time.monotonic_ns()
        self.stop = stop
        self.folder = folder
        self.timings = []
        self.last = self.origin
        folder.mkdir()
        self.observe("created")

    def remaining_ns(self):
        return self.stop - time.time_ns()

    def observe(self, label, **fields):
        now = time.monotonic_ns()
        info = dict(label=label, unix_ns=time.time_ns(), elapsed_ns=now - self.origin,
                    stage_ns=now - self.last, free_kib=disk(), **fields)
        self.last = now
        self.timings.append(info)
        with (self.folder / "events.jsonl").open("ab") as f:
            f.write(canonical(info))

    def put(self, name, payload):
        with (self.folder / name).open("xb") as output:
            output.write(canonical(payload))

    def execute(self, mode, command, payload, maximum):
        space()
        require(self.remaining_ns() > 0, "lease expired")
        self.observe(mode + "_start", packet=digest(payload))
        started = time.monotonic_ns()
        limit = started + maximum * 10**9
        output = self.folder / (mode + ".out")
        diagnostic = self.folder / (mode + ".err")
        with tempfile.TemporaryFile(dir=self.folder) as data, output.open("xb") as out, diagnostic.open("xb") as err:
            data.write(payload)
            data.seek(0)
            proc = subprocess.Popen(command, stdin=data, stdout=out, stderr=err, env=java.environment())
            try:
                reason, usage, lowest = self.monitor(proc, limit)
            except BaseException as e:
                if proc.returncode is None:
                    proc.kill()
                    proc.wait()
                self.observe(mode + "_interrupted", error=type(e).__name__, code=proc.returncode)
                raise
        raw = output.read_bytes()
        self.observe(mode + "_exit", reason=reason, code=proc.returncode, minimum_free_kib=lowest,
                     user_ns=round(usage.ru_utime * 1e9), system_ns=round(usage.ru_stime * 1e9),
                     faults=usage.ru_majflt, minor_faults=usage.ru_minflt,
                     max_rss_bytes=usage.ru_maxrss * (1 if platform.system() == "Darwin" else 1024),
                     output=digest(raw), stderr=digest(diagnostic.read_bytes()))
        require(reason == "exit" and proc.returncode == 0, "partial arm preserved")
        return raw

    def monitor(self, proc, limit):
        reason, lowest = "exit", disk()
        while True:
            pid, status, resources = os.wait4(proc.pid, os.WNOHANG)
            if pid:
                proc.returncode = os.waitstatus_to_exitcode(status)
                return reason, resources, lowest
            lowest = min(lowest, disk())
            if reason == "exit":
                if lowest <= LIMITS["minimum_free_kib"]:
                    reason = "disk"
                elif self.remaining_ns() <= 0:
                    reason = "lease"
                elif time.monotonic_ns() >= limit:
                    reason = "watchdog"
            if reason != "exit":
                try:
                    os.kill(proc.pid, 9)
                except ProcessLookupError:
                    pass
            time.sleep(0.2)
