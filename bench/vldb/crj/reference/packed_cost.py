#!/usr/bin/env python3
"""Single-worker CPU and completion checks for the compact SCC representation."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import platform
import resource
import sys
import tempfile
import time

from closed_probe import COUNT_ARMS, launch, additions

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from trials import attempt, checksum, inputs, schedule, session


def cpu():
    # Only the measured worker runs as a subprocess in the measured region.
    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    return round(usage.ru_utime * 1e9), round(usage.ru_stime * 1e9)


def worker(args, arm, queries, root):
    opts = argparse.Namespace(**vars(args))
    if arm == "before":
        opts.binary = args.before
    command = launch(opts, "count" if arm == "before" else arm, root, args.diagnostics)
    latency, failures, traces = [], [], []
    outcomes = Counter()
    start = cpu()
    with session(args.mode, command, opts) as engine:
        offsets = {}
        for r in range(-args.warmups, args.runs):
            elapsed = []
            for q in queries:
                result = attempt(engine, q, args.max_rows)
                outcomes[result["status"]] += 1
                elapsed.append(result.get(args.mode + "_ns"))
                if result["status"] != "ok":
                    failures.append(dict(repeat=r, **result))
                if args.diagnostics:
                    events = additions(root / "support.jsonl", offsets)
                    traces.append(dict(id=q[0], repeat=r, events=events))
            latency.append(elapsed)
        starts = engine.starts
    end = cpu()
    return dict(arm=arm, starts=starts, user_ns=end[0] - start[0], system_ns=end[1] - start[1],
                outcomes=outcomes, latency_ns=latency, failures=failures, traces=traces)


def run(args):
    args.wd = None
    args.max_rows, args.max_bytes = 100_000, 32 << 20
    args.grace, args.startup_timeout = 2, 120
    os.environ["RAYON_NUM_THREADS"] = str(args.threads)
    identity, queries = inputs(args)
    if identity["split"] != "closed-counts":
        raise ValueError("expected the closed-count suite")
    policies = (["before"] if args.before else []) + list(args.arms)
    plan = dict(schema="packed-scc-local-v1", workload=identity, order=[q[0] for q in queries],
                binary_sha256=checksum(args.binary), before_sha256=checksum(args.before) if args.before else None,
                store_sha256=checksum(args.store / "MANIFEST"), expected_triples=args.expected_triples,
                mode=args.mode, threads=args.threads, cache_mib=args.cache_mb, memory_mib=args.memory_mb,
                timeout_seconds=args.timeout, runs=args.runs, warmups=args.warmups, blocks=args.blocks,
                policies=policies, diagnostics=args.diagnostics, kernel=platform.release(), arch=platform.machine(),
                timestamp=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
    problems = Counter()
    with args.output.open("x") as stream:
        print(json.dumps(plan, separators=(",", ":")), file=stream, flush=True)
        for block, arm in schedule(policies, args.blocks):
            with tempfile.TemporaryDirectory(prefix="packed-scc-") as tmp:
                sample = worker(args, arm, queries, Path(tmp))
            print(json.dumps(dict(block=block, **sample), separators=(",", ":")), file=stream, flush=True)
            problems.update(sample["outcomes"])
            print(block, arm, sample["outcomes"], sample["user_ns"] + sample["system_ns"], flush=True)
    if checksum(args.store / "MANIFEST") != plan["store_sha256"] or checksum(args.binary) != plan["binary_sha256"]:
        raise ValueError("changing input")
    if args.before and checksum(args.before) != plan["before_sha256"]:
        raise ValueError("changing prior worker")
    return int(any(status not in ("ok", "memory_limit") for status in problems))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("suite", "store", "binary", "output"):
        p.add_argument(name, type=Path)
    p.add_argument("--before", type=Path)
    p.add_argument("--arms", choices=COUNT_ARMS, nargs="+", default=["count", "packed"])
    p.add_argument("--mode", choices=("ids", "http"), default="ids")
    p.add_argument("--diagnostics", action="store_true")
    for option, value in (("threads", 2), ("warmups", 1), ("runs", 3), ("blocks", 2),
                          ("memory-mb", 16), ("cache-mb", 128), ("timeout", 8)):
        p.add_argument("--" + option, type=int, default=value)
    args = p.parse_args()
    if len(set(args.arms)) != len(args.arms):
        p.error("distinct count plans required")
    if min(args.runs, args.blocks, args.memory_mb, args.cache_mb, args.timeout, args.threads) < 1 or args.warmups < 0:
        p.error("positive limits and nonnegative warmups required")
    raise SystemExit(run(args))
