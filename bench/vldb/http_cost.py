#!/usr/bin/env python3
"""Compare full HTTP drains and server CPU on the three large synthetic SELECTs.

RAYON_NUM_THREADS=4 python3 bench/vldb/http_cost.py bin/a bin/b 'stores/{suite}' cost.json

One fresh stats-off server per query and start, in ABBA order. Wall timing
includes a new loopback connection through the final byte. wait4 measures the
whole server process, including startup and two warm-ups. The client hashes
every response outside wall timing and checks one typed answer per query.
Exact wire equality also requires stable output order for these unordered SELECTs.
"""
import argparse
import hashlib
import http.client
import json
import os
from pathlib import Path
import platform
import signal
import socket
import statistics
import subprocess
import sys
import time
import urllib.parse

from run_queries import canonical, load_queries

# Typed multiset digests from bench/results/vldb-wave13/{lubm,watdiv}.json.
ANSWERS = {
    "lubm_q9_triangle_wcoj": [1200000, "8c2ef74526240c57795e3c25ccda76079f9f7a189f13464360b2bda1508f488e"],
    "lubm_q14_large_scan": [1200000, "08d2d84986f4d434984d8e21f066ab266b95b24b833d93deefbcdefbddfc5941"],
    "watdiv_c3_star_center": [833334, "1f71e4305eacc59ab29fd75fe104a422f847d993a77d050612dff447d8bf8a01"],
}


def linux_peak(pid):
    """VmHWM belongs to the current process image, excluding pre-exec RSS."""
    if not sys.platform.startswith("linux"):
        return None
    status = Path(f"/proc/{pid}/status")
    for line in status.read_text().splitlines():
        if line.startswith("VmHWM:"):
            _, value, unit = line.split()
            if unit == "kB" and int(value) > 0:
                return int(value)
    raise RuntimeError(f"missing Linux high-water mark in {status}")


def server_usage(usage, requests, image_peak=None):
    user = usage.ru_utime * 1000
    system = usage.ru_stime * 1000
    # Darwin reports bytes. Linux reports KiB.
    peak = usage.ru_maxrss // 1024 if sys.platform == "darwin" else usage.ru_maxrss
    return dict(server_user_ms=user, server_system_ms=system,
                server_cpu_ms_per_request=(user + system) / requests, wait4_peak_kib=peak,
                server_peak_kib=peak if image_peak is None else image_peak,
                peak_source="wait4" if image_peak is None else "VmHWM")


def ready(proc, port):
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(f"server exited during startup ({proc.returncode})")
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=1):
                return
        except OSError:
            time.sleep(.05)
    raise TimeoutError("server did not start")


def drain(port, request, *, media=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=180)
    headers = {"Accept": media or "application/sparql-results+json",
               "Content-Type": "application/x-www-form-urlencoded", "Connection": "close"}
    try:
        start = time.perf_counter_ns()
        conn.request("POST", "/sparql", request, headers)
        response = conn.getresponse()
        if response.status != 200:
            raise RuntimeError(f"HTTP {response.status}")
        body = response.read()
        elapsed = (time.perf_counter_ns() - start) / 1e6
        if media and response.getheader("Content-Type") != media + "; charset=utf-8":
            raise RuntimeError(f"unexpected content type {response.getheader('Content-Type')!r} for {media}")
        return elapsed, body
    finally:
        conn.close()


def stop(proc):
    os.kill(proc.pid, signal.SIGTERM)
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        pid, status, usage = os.wait4(proc.pid, os.WNOHANG)
        if pid:
            proc.returncode = os.waitstatus_to_exitcode(status)
            if proc.returncode != -signal.SIGTERM:
                raise RuntimeError(f"unexpected server exit ({proc.returncode})")
            return usage
        time.sleep(.01)
    raise TimeoutError("server did not stop")


def measure_start(binary, store, name, query, count, expected=None, answer=None, *, media=None):
    """Drain count requests on one fresh server and validate their complete response bodies."""
    if count < 1:
        raise ValueError("need a positive request count")
    request = urllib.parse.urlencode({"query": query}).encode()
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    cmd = [binary, "serve", store, str(port), "--disk", "--cache-mb=6144", "--no-stats"]
    # run_queries.server uses Popen.wait, which would reap the usage we need.
    proc = subprocess.Popen(cmd, env=dict(os.environ, TRIPLELIGHT_HOST="127.0.0.1"), stdout=subprocess.DEVNULL)
    samples = []
    wire = expected
    try:
        ready(proc, port)
        for i in range(count):
            elapsed, body = drain(port, request, media=media)
            samples.append(elapsed)
            digest = hashlib.sha256(body).hexdigest()
            if wire is None:
                wire = digest
            elif digest != wire:
                raise RuntimeError(f"wire mismatch for {name}, request {i + 1}: {digest} vs {wire}")
            # Retain one checked response for typed validation after the server exits.
            if i + 1 < count:
                del body
        # wait4 on Linux can include the benchmark driver's RSS between fork and exec.
        image_peak = linux_peak(proc.pid)
        usage = stop(proc)
    finally:
        if proc.returncode is None:
            proc.kill()
            proc.wait()
    if answer is not None and canonical(body, False) != answer:
        raise RuntimeError(f"typed answer mismatch for {name}")
    sample = server_usage(usage, len(samples), image_peak)
    sample.update(bytes=len(body), responses_checked=len(samples))
    return wire, sample, samples


def measure(binary, store, name, query, runs, expected, validate, *, media=None):
    # Parse and sort only after the last server in the ABBA block.
    wire, sample, samples = measure_start(binary, store, name, query, runs + 2, expected,
                                         ANSWERS[name] if validate else None, media=media)
    sample.update(warmup_ms=samples[:2], timed_ms=samples[2:], median_ms=statistics.median(samples[2:]))
    return wire, sample


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("stores", help="immutable build-disk path with literal {suite} placeholder")
    parser.add_argument("output", type=Path)
    parser.add_argument("--runs", type=int, default=10, help="timed drains per start, after two warm-ups")
    parser.add_argument("--only", nargs="+", choices=ANSWERS)
    args = parser.parse_args(argv)
    if args.runs < 1 or "{suite}" not in args.stores:
        parser.error("provide a positive run count and a store path containing {suite}")
    bins = {"A": args.baseline.resolve(), "B": args.candidate.resolve()}
    names = set(args.only or ANSWERS)
    queries = {}
    stores = {}
    for suite in ("lubm", "watdiv"):
        for name, q in load_queries("synthetic:" + suite):
            if name in names:
                queries[name] = (suite, q)
                stores[suite] = Path(args.stores.replace("{suite}", suite))
    if names != queries.keys():
        parser.error("missing synthetic queries")
    for suite, store in stores.items():
        if not (store / "MANIFEST").is_file() or (store / "CURRENT").exists():
            parser.error(f"provide the output of build-disk for {suite}")
    boot = Path("/proc/sys/kernel/random/boot_id")
    report = dict(
        timestamp=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        boot=boot.read_text().strip() if boot.exists() else None, kernel=platform.release(),
        platform=sys.platform, rayon_num_threads=os.environ.get("RAYON_NUM_THREADS"),
        order="ABBA", cache_mib=6144, stats=False, runs=args.runs,
        cpu_scope="server lifetime including startup and both warm-ups, divided by runs + 2",
        binary_sha256={k: hashlib.sha256(b.read_bytes()).hexdigest() for k, b in bins.items()},
        manifest_sha256={k: hashlib.sha256((s / "MANIFEST").read_bytes()).hexdigest() for k, s in stores.items()},
        query_sha256={k: hashlib.sha256(q.encode()).hexdigest() for k, (_, q) in queries.items()}, queries={},
    )
    for name, (suite, query) in queries.items():
        row = dict(answer=ANSWERS[name], wire_sha256=None, A=[], B=[])
        report["queries"][name] = row
        for i, label in enumerate(report["order"]):
            wire, sample = measure(bins[label], stores[suite], name, query, args.runs,
                                   row["wire_sha256"], validate=i == len(report["order"]) - 1)
            row["wire_sha256"] = wire
            row[label].append(sample)
            print(name, label, f"{sample['server_cpu_ms_per_request']:.3f} ms CPU/request",
                  f"{sample['median_ms']:.3f} ms median wall", sample["server_peak_kib"], "KiB", flush=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
