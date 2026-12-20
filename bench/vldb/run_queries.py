#!/usr/bin/env python3
"""Measure complete loopback SPARQL JSON drains. Run one server at a time."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import socket
import statistics
import subprocess
import time
import tempfile
import urllib.parse
import urllib.request
from contextlib import contextmanager, nullcontext


def canonical(body, ordered):
    data = json.loads(body)
    names = sorted(data["head"]["vars"])
    rows = []
    for row in data["results"]["bindings"]:
        # Include types, languages, unbound positions and duplicate rows.
        rows.append(json.dumps([row.get(k) for k in names], sort_keys=True, separators=(",", ":")).encode())
    if not ordered:
        rows.sort()
    digest = hashlib.sha256(json.dumps(names).encode())
    for row in rows:
        digest.update(b"\n")
        digest.update(row)
    return [len(rows), digest.hexdigest()]


def measure(url, query, runs, clear=False, ordered=False):
    req = urllib.request.Request(
        url, data=urllib.parse.urlencode({"query": query}).encode(),
        headers={"Accept": "application/sparql-results+json"},
    )
    samples, checks, cache = [], {}, []
    for i in range(runs + 2):
        if clear:
            with urllib.request.urlopen(url + "?cmd=clear-cache-complete", timeout=30) as resp:
                resp.read()
            with urllib.request.urlopen(url + "?cmd=cache-stats", timeout=30) as resp:
                state = json.load(resp)
            if "num-results-unpinned" not in state or any(state.values()):
                raise RuntimeError(f"Unexpected cache state {state}")
            cache.append(state["num-results-unpinned"])
        start = time.perf_counter_ns()
        with urllib.request.urlopen(req, timeout=180) as response:
            body = response.read()
        samples.append((time.perf_counter_ns() - start) / 1e6)
        # Memoize only byte-identical wire responses on the client. Every
        # request is drained, and every distinct body is checked outside timing.
        raw = hashlib.sha256(body).digest()
        if raw not in checks:
            checks[raw] = canonical(body, ordered)
        if checks[raw] != next(iter(checks.values())):
            raise RuntimeError("answer changed between drains")
        size = len(body)
        del body
    return dict(rows_sha256=checks[raw], bytes=size, warmup_ms=samples[:2],
                median_ms=statistics.median(samples[2:]), timed_ms=samples[2:],
                cache_entries_after_clear=cache)


@contextmanager
def server(binary, store, stats, *, plan_log=None, cache_mib=6144, query_memory_mib=None, leaf=None):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    cmd = [str(binary), "serve", str(store), str(port), "--disk", f"--cache-mb={cache_mib}"]
    if query_memory_mib is not None:
        if query_memory_mib < 1:
            raise ValueError("query_memory_mib must be positive")
        cmd.append(f"--query-memory-mb={query_memory_mib}")
    if not stats:
        cmd.append("--no-stats")
    # Keep diagnostics off the server's critical path, including after readiness.
    # An untimed diagnostic replay can supply a fresh, seekable log.
    env = None if plan_log is None else dict(os.environ, TRIPLELIGHT_TRACE_PLAN="1")
    with (tempfile.TemporaryFile() if plan_log is None else nullcontext(plan_log)) as log:
        proc = subprocess.Popen(leaf.command(cmd) if leaf else cmd, stdout=subprocess.DEVNULL, stderr=log, env=env)
        try:
            deadline = time.monotonic() + (300 if stats else 15)
            while time.monotonic() < deadline:
                # pread leaves the writer's shared file offset unchanged.
                messages = os.pread(log.fileno(), 65536, 0).decode(errors="replace")
                if proc.poll() is not None or "statistics failed" in messages:
                    raise RuntimeError(messages)
                if not stats or "statistics ready after" in messages:
                    try:
                        with socket.create_connection(("127.0.0.1", port), timeout=1):
                            break
                    except OSError:
                        pass
                time.sleep(.05)
            else:
                raise RuntimeError(f"server not ready: {messages}")
            if leaf:
                leaf.snapshot(proc)
            yield f"http://127.0.0.1:{port}/sparql", proc.pid
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()


def run(url, pid, queries, out, runs, clear=False):
    report = {}
    for name, q in queries:
        result = measure(url, q, runs, clear, "ORDER BY" in q.upper())
        if pid:
            status = Path(f"/proc/{pid}/status")
            if status.exists():
                result["server_peak_kib"] = int(status.read_text().split("VmHWM:")[1].split()[0])
        report[name] = result
        out.write_text(json.dumps(report, indent=2) + "\n")
        print(name, result["rows_sha256"][0], round(result["median_ms"], 3), flush=True)


def load_queries(suite):
    if suite == "synthetic:grouped-filters":
        from workload import grouped_filters
        return grouped_filters()
    if suite == "synthetic:grouped-slices":
        from workload import grouped_slices
        return grouped_slices()
    if suite == "synthetic:grouped-order":
        from workload import grouped_order
        return grouped_order()
    if suite == "synthetic:rankings":
        from workload import rankings
        return rankings()
    if suite.startswith("synthetic:"):
        from workload import SUITES
        return SUITES[suite.split(":", 1)[1]][1]
    files = sorted(Path(suite).glob("*.rq"))
    return [(p.stem, p.read_text()) for p in files if not p.name.startswith(".")]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite", help="directory of .rq files, or synthetic:bsbm/lubm/watdiv")
    parser.add_argument("output", type=Path)
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--stats", action="store_true")
    parser.add_argument("--binary", type=Path)
    parser.add_argument("--store", type=Path)
    parser.add_argument("--qlever", help="loopback server URL, ending in /")
    args = parser.parse_args()
    queries = load_queries(args.suite)
    if not queries or args.runs < 1:
        parser.error("need queries and at least one timed run")
    if args.qlever:
        if urllib.parse.urlsplit(args.qlever).hostname != "127.0.0.1":
            parser.error("use a dedicated local QLever process")
        run(args.qlever, None, queries, args.output, args.runs, True)
    else:
        if not args.binary or not args.store:
            parser.error("provide --binary and --store")
        with server(args.binary.resolve(), args.store, args.stats) as (url, pid):
            run(url, pid, queries, args.output, args.runs)
