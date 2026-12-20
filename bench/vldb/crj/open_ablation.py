#!/usr/bin/env python3
"""Build immutable open-star fixtures, run serial mirrored trials and audit all answers."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import subprocess
import sys

from check_trials import inspect, summarize
import trials
from workloads.open_counts import ORBIT_FAMILIES, PROJECTION_FAMILIES, generate

from open_metrics import ORBIT_TAGS, TRANSPOSE_TAGS, check_sample

PROFILES = {
    "default": dict(sizes=[16, 192], fanout=3),
    "pressure": dict(sizes=[32768], fanout=3,
                     families=("leaf", "domain", "overlap", "split", "chain"),
                     directions=("forward",)),
}
EXPERIMENTS = PROFILES | {"orbit": dict(sizes=[16, 192], fanout=3, families=ORBIT_FAMILIES)}
SUITES = EXPERIMENTS | {
    "transpose": dict(sizes=[16, 128, 192], fanout=3, families=PROJECTION_FAMILIES),
    "spray": dict(sizes=[32768, 65537], fanout=3, families=("spray",)),
}
POLICIES = ("main", "disabled", "open-witness", "open-overlap",
            "open-count", "open-pivot", "open-lazy", "open-compact")


def plan(profiles, modes, caps, passes):
    """Separate diagnostic workers and timing. Only pressure and spray are timed at 1 MiB."""
    for profile in profiles:
        for mode in modes:
            for cap in caps:
                for stage in passes:
                    if profile not in ("pressure", "spray") and stage == "timed" and cap == 1:
                        continue
                    yield profile, mode, cap, stage


def validate(suite, trial):
    """Fail on missing events or any wrong binding. Keep every refusal and timeout."""
    raw = (suite / "manifest.json").read_bytes()
    metadata = json.loads(raw)
    cases = {case["id"]: case for case in metadata["cases"]}
    info, records = inspect(trial)
    trials.require(info["dataset"]["workload_sha256"] == trials.digest(raw), "wrong fixture")
    trials.require(info["query_sha256"] == {name: c["query_sha256"] for name, c in cases.items()},
                   "query manifest drift")
    stats = {}
    for arm, samples in records.items():
        events = Counter()
        for sample in samples:
            case = cases[sample["id"]]
            if sample["status"] == "ok":
                trials.require(sample["typed"] == case["typed"], "wrong typed cardinality")
            for event in check_sample(sample, case, info):
                events[event["strategy"]] += 1
                if event.get("fallback"):
                    events["fallback"] += 1
                if event.get("pivot_declined"):
                    events["pivot_declined"] += 1
        stats[arm] = dict(events)
    return summarize(trial) | dict(sequence=stats, receipt_sha256=trials.checksum(trial / "complete.json"))


def build(exe, suite, profile):
    generate(suite, **SUITES[profile])
    store = suite / "store"
    with (suite / "build.log").open("xb") as log:
        subprocess.run([exe, "build-disk", suite / "graph.nt", store, "--build-external",
                        "--parallel-load=1", "--build-memory-mb=256"], check=True,
                       stdout=log, stderr=subprocess.STDOUT)
        subprocess.run([exe, "verify", store], check=True, stdout=log, stderr=subprocess.STDOUT)


def run(args):
    os.environ["RAYON_NUM_THREADS"] = str(args.threads)
    args.output.mkdir()
    jobs = list(plan(args.profiles, args.modes, args.memory_mb, args.passes))
    trials.require(jobs, "no matching trial")
    boot = trials.BOOT.read_bytes() if trials.BOOT.exists() else None
    for profile in dict.fromkeys(job[0] for job in jobs):
        build(args.main / "triplelight", args.output / profile, profile)
    failures = 0
    with (args.output / "reports.jsonl").open("x") as results:
        for profile, mode, cap, stage in jobs:
            if boot:
                trials.require(boot == trials.BOOT.read_bytes(), "changed boot")
            suite = args.output / profile
            trial = args.output / f"{profile}-{mode}-{cap}m-{stage}"
            cmd = [str(suite), str(suite / "store"), str(trial), "--mode", mode,
                   "--main", str(args.main), "--release", str(args.release), "--memory-mb", str(cap),
                   "--cache-mb", str(args.cache_mb), "--timeout", str(args.timeout),
                   "--blocks", str(args.blocks), "--warmups", str(args.warmups), "--runs", str(args.runs),
                   "--policies", *args.policies]
            if args.cgroup_parent:
                cmd += ["--cgroup-parent", str(args.cgroup_parent), "--cgroup-memory-mb", str(args.cgroup_memory_mb)]
            if stage == "diagnostics":
                cmd.append("--diagnostics")
            print(trial.name, flush=True)
            try:
                result = trials.main(cmd)
                trials.require(result == 0, "trial correctness failure")
                report = validate(suite, trial)
            except (OSError, ValueError, KeyError, StopIteration, subprocess.SubprocessError) as exc:
                print(trial.name, str(exc), file=sys.stderr, flush=True)
                report = dict(failed=type(exc).__name__)
                failures += 1
            print(json.dumps(dict(trial=trial.name, **report), separators=(",", ":")), file=results, flush=True)
    if boot:
        trials.require(boot == trials.BOOT.read_bytes(), "changed boot")
    return int(failures > 0)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="unused output directory")
    for field in ("main", "release"):
        parser.add_argument("--" + field, required=True, type=Path)
    for field, choices in (("profiles", tuple(PROFILES)), ("modes", ("ids", "http")),
                           ("passes", ("diagnostics", "timed")), ("policies", POLICIES)):
        options = {"profiles": tuple(SUITES), "policies": POLICIES + ORBIT_TAGS + TRANSPOSE_TAGS}.get(field, choices)
        parser.add_argument("--" + field, choices=options, nargs="+", default=list(choices))
    parser.add_argument("--memory-mb", type=int, nargs="+", default=[1, 8])
    parser.add_argument("--cgroup-parent", type=Path)
    for field, default in (("threads", 2), ("cache-mb", 512), ("blocks", 2), ("warmups", 1),
                           ("runs", 3), ("timeout", 60), ("cgroup-memory-mb", 12288)):
        parser.add_argument("--" + field, type=int, default=default)
    args = parser.parse_args()
    for values in (args.profiles, args.modes, args.passes, args.policies, args.memory_mb):
        if len(values) != len(set(values)):
            parser.error("duplicate schedule entry")
    if (min(args.threads, args.cache_mb, args.blocks, args.runs, args.timeout, args.cgroup_memory_mb,
            *args.memory_mb) < 1 or args.warmups < 0):
        parser.error("positive budgets and nonnegative warmups required")
    return run(args)


if __name__ == "__main__":
    raise SystemExit(main())
