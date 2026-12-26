#!/usr/bin/env python3
"""Collect a single expanded P sweep. No tracing, private queries or combined clocks."""

import argparse
import json
import os
from pathlib import Path
import platform
import sys
import time
import uuid

from paired_cases import FULL, SELECTION, encoded, require
from paired_subset import checksum, sample
from prepare import REVISION, cases, digest, manifest
import run
from worker import session, worker_env


P_REVISION = "83eafe4243f60b9a3620b5d4ee3261bd68a6db89"
IMPORT = "ee223f88e1d9c1b535daf06c45cc22025bf3ee67af19439cad1c14112218ff1c"
BINARIES = {
    "ids": "88ea24110a88c6b8d64467ba069f83c2026070b8810c0efe163d9bc4561717e4",
    "http": "ef345d318d97c3146ad2c9525e12a04982427902419b7a6b233ac3200cac8e91",
}
STORE = "6dba55f253a8fb23b1c81c0dde2050990ecae31d50756dab6e30b28be495d202"
SCHEDULE = {"gate": "3a1a1a09571d6b3e4a863e248e21a55375d9b730fa86074139b74acd5a9d891a", "full": FULL}
V3 = SELECTION["reference_sha256"]
BASE = dict(chain="paid-pivots", product="anchors", sip="auto", anchor="frontier", crj="meeting")
# None means that the isolated worker receives no override for this axis.
EXTRAS = {
    "bridge": ("TL_CRJ_BRIDGE", ("bits",)),
    "closed": ("TL_CRJ_CLOSED", ("components",)),
    "support": ("TL_CRJ_SUPPORT", ("bits",)),
    "crj_select": ("TL_CRJ_SELECT", ("bound",)),
    "path_factor": ("TL_FACTOR_PATH", ("both",)),
    "disjoint": ("TL_CRJ_DISJOINT", ("1", "loop-guards")),
}
SOURCES = (
    "expanded_run.py", "expanded_full.sh", "delegated.sh", "paired_cases.py", "paired_subset.py", "paired_trace.py",
    "prepare.py", "variant.json", "run.py", "worker.py", "dispatch.py", "framed.py",
    "../run_queries.py", "../cgroup_v2.py", "residency.py", "../layout_trials.py", "../storage.py",
)
GROUP_MIB = 12288


def collector():
    root = Path(__file__).resolve().parent
    return digest(encoded({name: checksum(root / name) for name in SOURCES}))


def environment(policy):
    require(policy.keys() == BASE.keys() | EXTRAS.keys(), "unknown or missing policy")
    require(all(policy[k] == value for k, value in BASE.items()), "different base treatment")
    controls = dict(TL_PHYSICAL="chain=paid-pivots,product=anchors,sip=auto",
                    TL_CRJ_ANCHOR="frontier", TL_CRJ="meeting")
    for axis, (key, choices) in EXTRAS.items():
        if policy[axis] is not None:
            require(policy[axis] in choices, f"unsupported {axis}")
            controls[key] = policy[axis]
    return controls


def registration(mode, suite, policy, pin):
    require(pin == collector(), "collector source mismatch")
    return parameters(mode, suite, policy, pin)


def parameters(mode, suite, policy, pin):
    """Shared registration schema. Callers authenticate the source commitment."""
    require(mode in BINARIES and suite in SCHEDULE, "unknown mode or suite")
    graph = run.graph(False)
    return dict(
        format="wdbench-expanded-run-v1", collector_sha256=pin, source_revision=P_REVISION,
        suite=suite, source_commit=REVISION, query_manifest_sha256=SCHEDULE[suite], import_sha256=IMPORT,
        **graph, expected_triples=run.TRIPLES, graph_check="cardinality only", manifest_sha256=STORE,
        reference_sha256=V3, reference_variant=graph["graph_variant"], cross_variant=False,
        blank_node_check=run.ISOLATED_BNODES, binaries={mode: BINARIES[mode]},
        system="Linux", rayon_num_threads="4", stats=False, phase="timing", dispatch_log=False,
        requested=policy, environment=environment(policy), isolate_policies=True,
        cache_mib=6144, memory_mib=1024, max_rows=100_000, max_bytes=32 << 20,
        timeout_s=60.0, grace_s=2.0, startup_timeout_s=300,
        cgroup_v2={"memory.max": GROUP_MIB << 20, "memory.swap.max": 0, "memory.oom.group": 1},
    )


def options(argv):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ("source", "store", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--collector-sha256", required=True)
    parser.add_argument("--suite", required=True, choices=SCHEDULE)
    parser.add_argument("--reference", required=True, type=Path)
    parser.add_argument("--cgroup-parent", required=True, type=Path)
    group = parser.add_mutually_exclusive_group(required=True)
    for mode in BINARIES:
        group.add_argument("--" + mode, type=Path)
    for name, value in BASE.items():
        parser.add_argument("--" + name, required=True, choices=[value])
    for axis, (_, values) in EXTRAS.items():
        parser.add_argument("--" + axis.replace("_", "-"), choices=values)
    switches = [arg.split("=")[0] for arg in argv if arg.startswith("--")]
    if len(switches) != len(set(switches)):
        parser.error("duplicate switch")
    return parser.parse_args(argv)


def prepare(args):
    mode = "ids" if args.ids else "http"
    binary = getattr(args, mode).resolve(strict=True)
    policy = {name: getattr(args, name) for name in (*BASE, *EXTRAS)}
    config = registration(mode, args.suite, policy, args.collector_sha256)
    require(platform.system() == config["system"] and os.environ.get("RAYON_NUM_THREADS") == "4",
            "expected Linux with RAYON_NUM_THREADS=4")
    require(checksum(binary) == BINARIES[mode], "wrong P binary")
    require(not (args.store / "CURRENT").exists() and checksum(args.store / "MANIFEST") == STORE,
            "wrong store")
    selected = cases(args.source, args.suite)
    schedule = manifest(selected, args.suite)
    require(digest(encoded(schedule)) == SCHEDULE[args.suite], "wrong schedule")
    binding = dict(schedule, **run.graph(False), expected_triples=run.TRIPLES, blank_node_check=run.ISOLATED_BNODES)
    expected = run.reference(args.reference, binding)
    require(all(binding[k] == config[k] for k in ("reference_sha256", "reference_variant", "cross_variant")),
            "wrong V3 reference")
    args.cache_mb, args.memory_mb = config["cache_mib"], config["memory_mib"]
    args.timeout, args.grace, args.startup_timeout = config["timeout_s"], config["grace_s"], config["startup_timeout_s"]
    args.max_bytes, args.max_rows = config["max_bytes"], config["max_rows"]
    args.expected_triples, args.blank_node_check = run.TRIPLES, run.ISOLATED_BNODES
    args.isolate_policies, args.crj_tape = True, False
    controls = {k: v for k, v in worker_env(args).items() if k.startswith(("TL_", "TRIPLELIGHT_"))}
    require(controls == config["environment"], "worker policy drift")
    args.cgroup = run.Budget(args.cgroup_parent, GROUP_MIB)
    require(args.cgroup.controls == config["cgroup_v2"], "cgroup mismatch")
    boot = Path("/proc/sys/kernel/random/boot_id").read_bytes()
    require(boot == (str(uuid.UUID(boot.decode().strip())) + "\n").encode(), "invalid boot ID")
    config.update(timestamp=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                  kernel_sha256=digest(platform.release().encode()), boot_sha256=digest(boot.strip()),
                  residency_boot_sha256=digest(boot))
    return config, mode, binary, selected, expected


def main(argv):
    if argv == ["--collector-digest"]:
        print(collector())
        return 0
    args = options(argv)
    config, mode, binary, selected, expected = prepare(args)
    args.output.mkdir(mode=0o700)
    (args.output / "receipt.json").write_bytes(encoded(config))
    records = {mode: {}}
    try:
        with (args.output / "samples.jsonl").open("x") as stream, session(mode, binary, args) as worker:
            for case in selected:
                row = sample(worker, None, args, case, expected)
                print(json.dumps(row, separators=(",", ":")), file=stream, flush=True)
                records[mode][case.key] = row
    finally:
        totals = run.coverage(selected, records)
        (args.output / "coverage.json").write_bytes(encoded(totals))
    print(json.dumps(totals["all"], sort_keys=True))
    return int(any(row["reference"] == "mismatch" or row["status"] == "invalid_answer"
                   for row in records[mode].values()))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
