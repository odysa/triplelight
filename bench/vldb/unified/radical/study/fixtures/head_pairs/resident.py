"""Observe one Darwin worker and its time wrapper. Never compare elapsed time."""

import os
import platform
import re
import resource
import subprocess
import time

import audit
import campaign


def _snapshot(group):
    ps = subprocess.run(
        ["/bin/ps", "-o", "pgid=,rss=,vsz=", "-g", str(group)],
        capture_output=True,
        text=True,
        timeout=5,
    )
    if ps.returncode and ps.stderr:
        raise ValueError("ps failed")
    rows = [list(map(int, line.split())) for line in ps.stdout.splitlines()]
    if any(row[0] != group for row in rows):
        raise ValueError("unexpected worker group")
    rss = 1024 * sum(row[1] for row in rows)
    virtual = 1024 * max((row[2] for row in rows), default=0)
    return rss, virtual


def _protect():
    resource.setrlimit(resource.RLIMIT_FSIZE, (campaign.MAXFILE, campaign.MAXFILE))


def worker(args, parse=audit.fields):
    if platform.system() != "Darwin":
        raise ValueError("Darwin observer required")
    start = campaign.now()
    due = time.monotonic() + campaign.TIMEOUT
    sampled = virtual = samples = 0
    with subprocess.Popen(
        ["/usr/bin/time", "-lp", *map(str, args)],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        start_new_session=True,
        preexec_fn=_protect,
        env={**os.environ, "LC_ALL": "C"},
    ) as process:
        try:
            while True:
                try:
                    stdout, stderr = process.communicate(timeout=0.25)
                    break
                except subprocess.TimeoutExpired:
                    if time.monotonic() >= due:
                        raise ValueError("worker timed out") from None
                    rss, vsz = _snapshot(process.pid)
                    if rss:
                        samples += 1
                        sampled = max(sampled, rss)
                        virtual = max(virtual, vsz)
                    if sampled >= audit.RSS:
                        raise ValueError(f"worker RSS exceeded allowance {sampled}")
        finally:
            if process.poll() is None:
                os.killpg(process.pid, 9)
                process.communicate()
    if process.returncode:
        raise ValueError(f"worker exit {process.returncode}")

    def metric(key):
        match = re.search(r"(\d+)\s+" + key, stderr)
        if match is None:
            raise ValueError(f"missing metric {key}")
        return int(match[1])

    peak = metric("maximum resident set size")
    footprint = metric("peak memory footprint")
    if not (0 < peak < audit.RSS and 0 < footprint < audit.RSS):
        raise ValueError(f"worker too large {peak} {footprint}")
    return dict(
        start=start,
        peak=peak,
        footprint=footprint,
        samples=samples,
        group_rss=sampled,
        virtual=virtual,
        counters=parse(stdout),
    )
