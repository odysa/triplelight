#!/usr/bin/env python3
"""Measure adaptive column admission on one generated graph, from request one."""
import argparse
import hashlib
import itertools
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
import tempfile
import time
import urllib.request

from cases import generate, oracle, phases, workload

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from run_queries import canonical, server


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as src:
        for chunk in iter(lambda: src.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def memory(pid):
    status = Path(f"/proc/{pid}/status")
    if status.exists():
        fields = dict(re.findall(r"^(VmRSS|VmHWM):\s+(\d+) kB", status.read_text(), re.M))
        return dict(rss_kib=int(fields["VmRSS"]), peak_kib=int(fields["VmHWM"]))
    # macOS ps reports instantaneous RSS in KiB. Don't fake a high-water mark.
    return dict(rss_kib=int(subprocess.check_output(["ps", "-o", "rss=", "-p", str(pid)])))


def post(client, url, query):
    req = urllib.request.Request(url, data=query.encode(), headers={
        "Content-Type": "application/sparql-query", "Accept": "application/sparql-results+json"})
    start = time.perf_counter_ns()
    with client.open(req, timeout=180) as resp:
        body = resp.read()
    return body, (time.perf_counter_ns() - start) / 1e6


def trace(log, pos):
    # Do not change the file offset shared with the running child.
    end = os.fstat(log.fileno()).st_size
    lines = os.pread(log.fileno(), end - pos, pos).decode(errors="replace")
    strategies = re.findall(r"^plan_trace strategy=(\S+)", lines, re.M)
    if not strategies:
        raise RuntimeError(f"missing plan trace: {lines}")
    events = []
    for line in re.findall(r"^column_cache (.*)", lines, re.M):
        events.append({k: int(v) if v.isdigit() else v for k, v in re.findall(r"(\w+)=(\S+)", line)})
    return dict(strategies=strategies, cache=events)


def replay(binary, store, queries, cache_mib, log=None):
    samples = []
    # Avoid charging the first process for client setup or OS proxy discovery.
    client = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with server(binary, store, stats=True, plan_log=log, cache_mib=cache_mib) as (url, pid):
        initial = memory(pid)
        for q in queries:
            if log:
                pos = os.fstat(log.fileno()).st_size
            body, ms = post(client, url, q["query"])
            mem = memory(pid) if not log else None
            actual = canonical(body, ordered=False)
            if actual != q["expected"]:
                raise RuntimeError(f"{binary} {q['phase']} step {q['step']}: {actual} != {q['expected']}")
            if log:
                samples.append(trace(log, pos))
            else:
                samples.append(dict(ms=ms, bytes=len(body), answer=actual, **mem))
    return dict(initial=initial, samples=samples)


def compare(a, b):
    """First prefix where B has paid for itself and stays ahead to the last request."""
    saved = list(itertools.accumulate(x["ms"] - y["ms"] for x, y in zip(a, b, strict=True)))
    last_loss = max((i for i, delta in enumerate(saved, 1) if delta <= 0), default=0)
    return dict(cumulative_saved_ms=saved, break_even=last_loss + 1 if last_loss < len(saved) else None)


def run(args, work):
    binaries = {"A": args.binary.resolve()}
    if args.candidate:
        binaries["B"] = args.candidate.resolve()
    nt, store = work / "input.nt", work / "store"
    generate(nt, args.subjects, args.pressure or args.shift)
    groups, domains = oracle(nt)
    queries = list(workload(groups, args.requests, canonical, args.pressure, args.shift))
    subprocess.run([binaries["A"], "build-disk", nt, store, "--build-external"], check=True)
    joined = {case: sum(n for n, _ in rows.values()) for case, rows in groups.items()}
    boot = Path("/proc/sys/kernel/random/boot_id")
    report = dict(timestamp=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                  platform=platform.platform(), boot=boot.read_text().strip() if boot.exists() else None,
                  python=platform.python_version(), threads=os.getenv("RAYON_NUM_THREADS"),
                  requests_per_phase=args.requests, trials_requested=args.trials, joined_rows=joined,
                  subjects=args.subjects, pressure=args.pressure, shift=args.shift, stats=True, cache_mib=args.cache_mib, domains=domains,
                  binary_sha256={k: sha256(v) for k, v in binaries.items()},
                  input_sha256=sha256(nt), manifest_sha256=sha256(store / "MANIFEST"),
                  queries=queries, trials=[], traces={})
    for trial in range(args.trials):
        order = list(reversed(binaries)) if trial % 2 else list(binaries)
        runs = {}
        pair = dict(order=order, runs=runs)
        for label in order:
            result = replay(binaries[label], store, queries, args.cache_mib)
            runs[label] = result
            total = sum(s["ms"] for s in result["samples"])
            print(f"trial {trial + 1} {label} {total:.3f} ms, {len(queries)} typed answers OK", flush=True)
        if args.candidate:
            a, b = runs["A"]["samples"], runs["B"]["samples"]
            pair["overall"] = compare(a, b)
            pair["phases"] = {}
            start = 0
            for phase, _, parameters in phases(args.requests, args.pressure, args.shift):
                end = start + len(parameters)
                pair["phases"][phase] = compare(a[start:end], b[start:end])
                start = end
            print("break-even", {p: stats["break_even"] for p, stats in pair["phases"].items()})
        report["trials"].append(pair)
        args.output.write_text(json.dumps(report, indent=2) + "\n")
    # Trace in independent processes after the last timed trial.
    for label, binary in binaries.items():
        with tempfile.TemporaryFile() as log:
            report["traces"][label] = replay(binary, store, queries, args.cache_mib, log)["samples"]
    args.output.write_text(json.dumps(report, indent=2) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--binary", required=True, type=Path, help="baseline release server")
    parser.add_argument("--candidate", type=Path, help="compare a second binary on the same disk base")
    parser.add_argument("--subjects", type=int, default=200_000, help="subject count (default 200000)")
    parser.add_argument("--requests", type=int, default=8, help="distinct requests per phase (3–32)")
    parser.add_argument("--trials", type=int, default=2, help="fresh processes, alternating AB/BA")
    parser.add_argument("--cache-mib", type=int, default=6144, help="server cache budget in MiB")
    schedule = parser.add_mutually_exclusive_group()
    schedule.add_argument("--shift", action="store_true", help="move from two frequent pairs to two fresh pairs")
    schedule.add_argument("--pressure", action="store_true", help="revisit three hot pairs after a burst of new pairs")
    args = parser.parse_args()
    if args.cache_mib < 1:
        parser.error("cache budget must be positive")
    if args.subjects < 10000 or not 3 <= args.requests <= 32 or args.trials < 1:
        parser.error("need at least 10000 subjects, 3–32 requests and at least one trial")
    if any(k.startswith("TRIPLELIGHT_TRACE") for k in os.environ):
        parser.error("unset TRIPLELIGHT_TRACE* for uninstrumented timing")
    with tempfile.TemporaryDirectory() as work:
        run(args, Path(work))


if __name__ == "__main__":
    main()
