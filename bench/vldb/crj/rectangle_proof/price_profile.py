"""Paired offline solver costs. Each process starts from a fresh integer graph."""
import argparse
from dataclasses import asdict
import gc
import hashlib
import json
import os
from pathlib import Path
import platform
import resource
import subprocess
import sys
import time

from .first_cut import optimum
from .price_shapes import CASES, shape
from .sparse_cut import solve as baseline
from .sparse_price import solve


def _worker(name, reverse, method):
    inputs, expected = shape(name, reverse)
    gc.collect()
    start_wall = time.perf_counter_ns()
    start_cpu = time.process_time_ns()
    if method == "price":
        vector, certificate, report = solve(*inputs, inverse=reverse)
        actual = certificate.count, vector.cost, certificate.exceptions
        probes = report.events_read if report else certificate.paired + certificate.full_probes
    elif method == "cut":
        report, vector = baseline(*inputs, method="delete", inverse=reverse)
        actual = report.count, vector.cost, report.exceptions
        probes = report.events_read
    else:
        report = optimum(*inputs, inverse=reverse)
        actual = report.count, report.optimum, 0
        probes = report.events_read
    cpu = time.process_time_ns() - start_cpu
    wall = time.perf_counter_ns() - start_wall
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    unit = 1 if sys.platform == "darwin" else 1024
    record = dict(status="ok" if actual == expected else "mismatch", count=actual[0], cost=actual[1],
                  exceptions=actual[2], probes=probes, cpu_ns=cpu, wall_ns=wall, peak_bytes=unit * peak,
                  vertices=report.vertices if report else 0, arcs=report.arcs if report else 0)
    if method == "price":
        record["price"] = asdict(certificate)
    return record


def _emit(record):
    print(json.dumps(record, sort_keys=True, separators=(",", ":")), flush=True)


def _attempt(name, reverse, method):
    cmd = [sys.executable, "-B", "-m", __spec__.name, "--worker", name, str(int(reverse)), method]
    proc = subprocess.run(cmd, capture_output=True, env=dict(os.environ, PYTHONHASHSEED="0"))
    if proc.returncode:
        sys.stderr.buffer.write(proc.stderr)
        return dict(status="worker_error", code=proc.returncode,
                    stderr_sha256=hashlib.sha256(proc.stderr).hexdigest())
    return json.loads(proc.stdout)


def profile(rounds):
    if sys.platform not in ("darwin", "linux") or rounds < 1:
        raise ValueError("requires positive rounds and known RSS units")
    code = Path(__file__).parent
    scripts = [*code.glob("*.py"), code.parent / "oracle" / "cut.py"]
    sources = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in scripts
               if p.stem in ("sparse_cut", "sparse_price", "price_profile", "price_shapes",
                             "sparse_checks", "cut", "contacts", "first_cut", "reserve", "walks")}
    _emit(dict(rounds=rounds, python=platform.python_version(), os=platform.system(),
               kernel=platform.release(), arch=platform.machine(), sources=sources))
    errors = 0
    for index in range(rounds):
        for position, (name, (tag, _, _)) in enumerate(CASES.items()):
            for reverse in (False, True):
                arms = ["cut", "price"]
                if tag in ("hub", "empty", "mixed"):
                    arms.append("formula")
                start = (index + position + reverse) % len(arms)
                for method in arms[start:] + arms[:start]:
                    result = _attempt(name, reverse, method)
                    errors += result["status"] != "ok"
                    _emit(dict(name=name, reverse=reverse, method=method, index=index, **result))
    if errors:
        raise SystemExit(f"{errors} failed attempts")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--rounds", type=int, default=4)
    cli.add_argument("--worker", nargs=3, help=argparse.SUPPRESS)
    options = cli.parse_args()
    if options.worker:
        name, reverse, arm = options.worker
        _emit(_worker(name, bool(int(reverse)), arm))
    else:
        profile(options.rounds)
