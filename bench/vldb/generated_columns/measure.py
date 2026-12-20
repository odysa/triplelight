#!/usr/bin/env python3
"""Handwritten aggregate stress queries over unmodified UBA and WatDiv output."""
import argparse
from collections import Counter
from itertools import cycle
import json
import os
from pathlib import Path
import platform
import sqlite3
import subprocess
import sys
import tempfile
import time

from reference import PHASES, oracle

# Use the same first-request HTTP timing, typed bag digest, RSS sampling and
# cache event parser as the controlled admission experiment.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "admission"))
from run import canonical, compare, replay, sha256


PRIME = 16
MIX = 84


def interleave(queries, ratio):
    """Fill the cache with the first pair, then keep testing both pairs."""
    names = list(dict.fromkeys(q["phase"] for q in queries))
    old, new = (cycle([q for q in queries if q["phase"] == name]) for name in names)
    steps = Counter()
    for i in range(PRIME + MIX):
        priming = i < PRIME
        revisit = (i - PRIME + 1) % (ratio + 1) == 0
        q = next(old if priming or revisit else new)
        steps[q["phase"]] += 1
        yield dict(q, step=steps[q["phase"]], stage="prime" if priming else "mix")


def matching_pair(trace):
    """A factorized plan alone also covers the ordinary index implementation."""
    supplied = {e["predicate"] for e in trace["cache"]
                if e["status"] in ("ready", "hit") and e.get("reason") != "point_fallback"}
    return "factorized-tree" in trace["strategies"] and len(supplied) == 2


def coverage_error(traces, mode):
    if mode == "pair" and not any(map(matching_pair, traces)):
        return "no factorized query received both projections"
    if mode == "control":
        if any(map(matching_pair, traces)):
            return "unexpected column pair in control"
        if not any("factorized-tree" in t["strategies"] and
                   len({e["predicate"] for e in t["cache"]}) >= 2 and
                   any(e["status"] in ("rejected", "budget", "cap") for e in t["cache"])
                   for t in traces):
            return "no trace evidence of a declined projection"


def experiment(args, work):
    report = dict(workload="handwritten-grouped-counts", dataset=args.dataset,
                  timestamp=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                  platform=platform.platform(), python=platform.python_version(),
                  sqlite=sqlite3.sqlite_version, levels=args.levels,
                  selective_first=args.selective_first, coverage_requirement=args.coverage)
    report.update(oracle(args.dataset, args.input, work / "reference.sqlite", canonical,
                         args.levels, args.selective_first))
    if args.interleave:
        report["interleave"] = args.interleave
        report["queries"] = list(interleave(report["queries"], args.interleave))
    queries = report["queries"]
    for q in queries:
        print(q["phase"], q["step"], q["label"], "weighted" if q["weighted"] else "basic",
              q["bindings"], "bindings", q["expected"][0], "groups", flush=True)
    if args.oracle_only:
        args.output.write_text(json.dumps(report, indent=2) + "\n")
        return

    binaries = {"A": args.binary.resolve()}
    if args.candidate:
        binaries["B"] = args.candidate.resolve()
    store = args.store or work / "base"
    if not args.store:
        subprocess.run([binaries["A"], "build-disk", args.input, store, "--build-external"], check=True)
    boot = Path("/proc/sys/kernel/random/boot_id")
    report.update(threads=os.getenv("RAYON_NUM_THREADS"), cache_mib=args.cache_mib, stats=True,
                  boot=boot.read_text().strip() if boot.exists() else None,
                  binary_sha256={k: sha256(v) for k, v in binaries.items()},
                  prebuilt=bool(args.store), manifest_sha256=sha256(store / "MANIFEST"),
                  trials_requested=args.trials, trials=[], traces={}, coverage={})
    for trial in range(args.trials):
        order = list(reversed(binaries)) if trial % 2 else list(binaries)
        pair = dict(order=order, runs={})
        for label in order:
            run = replay(binaries[label], store, queries, args.cache_mib)
            pair["runs"][label] = run
            total = sum(s["ms"] for s in run["samples"])
            print(f"trial {trial + 1} {label} {total:.3f} ms, {len(queries)} typed answers OK", flush=True)
        if args.candidate:
            a, b = (pair["runs"][k]["samples"] for k in "AB")
            pair["overall"] = compare(a, b)
            if args.interleave:
                pair["mix"] = compare(a[PRIME:], b[PRIME:])
            pair["phases"] = {}
            for phase in report["phases"]:
                indices = [i for i, q in enumerate(queries) if q["phase"] == phase]
                pair["phases"][phase] = compare([a[i] for i in indices], [b[i] for i in indices])
        report["trials"].append(pair)
        args.output.write_text(json.dumps(report, indent=2) + "\n")

    # Do not interleave diagnostic processes with measurements.
    failures = []
    for label, binary in binaries.items():
        with tempfile.TemporaryFile() as log:
            traces = replay(binary, store, queries, args.cache_mib, log)["samples"]
        report["traces"][label] = [dict(t, pair_available=matching_pair(t)) for t in traces]
        report["coverage"][label] = {}
        mode = args.coverage if label == ("B" if args.candidate else "A") else None
        for phase in report["phases"]:
            events = [t for q, t in zip(queries, traces, strict=True) if q["phase"] == phase]
            supplied = [i for i, t in enumerate(events, 1) if matching_pair(t)]
            error = coverage_error(events, mode)
            report["coverage"][label][phase] = dict(paired_steps=supplied, error=error)
            print(label, phase, "paired columns at steps", supplied)
            if error:
                failures.append(f"{label} {phase} {error}")
    args.output.write_text(json.dumps(report, indent=2) + "\n")
    if failures:
        raise RuntimeError(", ".join(failures) + " (typed results saved)")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", choices=PHASES)
    parser.add_argument("input", type=Path, help="generated N-Triples file")
    parser.add_argument("output", type=Path, help="JSON report")
    parser.add_argument("--binary", type=Path, help="baseline release server")
    parser.add_argument("--candidate", type=Path, help="second release server on the same base")
    parser.add_argument("--store", type=Path, help="reuse a matching disk base with a MANIFEST")
    parser.add_argument("--levels", type=int, default=4, help="label support ranks per phase (default 4)")
    parser.add_argument("--selective-first", action="store_true", help="start each phase at the rare end")
    parser.add_argument("--interleave", type=int, metavar="N",
                        help="prime the first pair, then issue N requests to the second per revisit")
    parser.add_argument("--trials", type=int, default=2, help="fresh processes in AB, BA order (default 2)")
    parser.add_argument("--cache-mib", type=int, default=6144, help="server cache budget (default 6144 MiB)")
    parser.add_argument("--oracle-only", action="store_true", help="generate and check the query set without a server")
    coverage = parser.add_mutually_exclusive_group()
    coverage.add_argument("--require-pair", dest="coverage", action="store_const", const="pair",
                          help="require both projections at least once per phase on B (or A alone)")
    coverage.add_argument("--require-no-pair", dest="coverage", action="store_const", const="control",
                          help="require a traced control with no paired projections on B (or A alone)")
    args = parser.parse_args()
    if args.interleave is not None and not 1 <= args.interleave < MIX:
        parser.error(f"--interleave needs 1 to {MIX - 1} requests before each revisit")
    if args.levels < 2 or args.trials < 1 or args.cache_mib < 1:
        parser.error("need at least 2 levels and positive --trials and --cache-mib")
    if args.oracle_only and (args.binary or args.candidate or args.store or args.coverage):
        parser.error("omit server options with --oracle-only")
    if not args.oracle_only and not args.binary:
        parser.error("--binary is required unless --oracle-only is set")
    if args.output.resolve() == args.input.resolve():
        parser.error("use a separate report path")
    if not args.oracle_only and any(k.startswith("TRIPLELIGHT_TRACE") for k in os.environ):
        parser.error("unset TRIPLELIGHT_TRACE* during timing")
    with tempfile.TemporaryDirectory() as work:
        experiment(args, Path(work))


if __name__ == "__main__":
    main()
