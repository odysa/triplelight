#!/usr/bin/env python3
"""Single-core, same-boot reachability scheduling and physical-layout controls."""
from argparse import ArgumentParser, Namespace
from collections import Counter
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import time

from check_trials import inspect, summarize
from replay_campaign import check_fixture, check_logs, generate
from trials import BOOT, DEFAULT_POLICIES, FILES, checksum, require

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import layout_trials as layout

COVER = (*DEFAULT_POLICIES, "cover", "cover-reverse", "matched")
PHYSICAL = ("main", "disabled", "meeting", "frame-control", "frame-meeting", "frame-packed",
            "frame-carry", "frame-project", "frame-project-carry")
JOINT = tuple(f"{arm}+{policy}" for arm in COVER[-3:] for policy in ("control", "project-carry"))
COLD = ("main", "disabled", "meeting", "frame-meeting", "frame-project-carry")
LAYOUTS = ("control", "adaptive", "shared", "combined")
CROSS = ("strategy", "reason", "rows", "sources", "targets", "pairs", "events", "rounds", "edges",
         "matched_pairs", "matching_probes", "matching_passes", "opened_forward", "opened_reverse",
         "demand_sha256")


def schedule():
    """Pressure and instrumentation have separate workers and no timing weight."""
    for mode in FILES:
        for split in ("tiny", "train", "tradeoff", "held"):
            yield split, "control", mode, "diagnostic", 32, COVER
        yield "held", "control", mode, "diagnostic", 1, COVER
        yield "held", "control", mode, "timed", 32, COVER
        yield "joint", "combined", mode, "diagnostic", 32, JOINT
    for i, arm in enumerate(LAYOUTS):
        for mode in list(FILES)[::1 if i % 2 == 0 else -1]:
            for cap in (1, 32):
                yield "frames", arm, mode, "diagnostic", cap, PHYSICAL
            yield "frames", arm, mode, "timed", 32, PHYSICAL
            yield "cold", arm, mode, "cache", 32, COLD


def save(path, value):
    with path.open("x") as out:
        print(json.dumps(value, sort_keys=True, indent=2), file=out)


def subset(source, destination, name):
    """Link only the immutable synthetic source and selected query bytes."""
    destination.mkdir()
    (destination / "queries").mkdir()
    os.link(source / "graph.nt", destination / "graph.nt")
    meta = json.loads((source / "manifest.json").read_bytes())
    meta["split"] = name
    if name == "cold":
        meta["cases"] = [c for c in meta["cases"] if c["id"] == "woven-miss-16384"]
        require(len(meta["cases"]) == 1, "missing cache query")
    for case in meta["cases"]:
        query = Path("queries") / (case["id"] + ".rq")
        os.link(source / query, destination / query)
    save(destination / "manifest.json", meta)


def build_panel(args, panel, proof):
    source = args.work / panel
    reference = generate.generate(source, panel, generate.SIZES[panel])
    ledger, builds = {}, {}
    for arm in ("main", *(LAYOUTS if panel == "frames" else ("control",))):
        release = args.main if arm == "main" else args.release
        directory = args.work / f"{panel}-{arm}"
        directory.mkdir()
        _, share, adaptive = layout.NAMES[arm]
        limits = Namespace(source=source / "graph.nt", builders=1, build_memory=256,
                           interval=5, expected_triples=reference["triples"])
        with layout.controls(share, adaptive, directory):
            record = layout.build(limits, directory, release, arm)
        require(record["formats"] == layout.formats(arm), "wrong on-disk representation")
        layout.parity(ledger, arm, record["files"])
        builds[arm] = record
        save(args.output / f"build-{panel}-{arm}.json", record)
    proof[panel] = {k: v["files"]["MANIFEST"]["sha256"] for k, v in builds.items()}
    if panel == "frames":
        for name in ("cold", "joint"):
            subset(source, args.work / name, name)


def check_joint(rows):
    for arm in COVER[-3:]:
        before, after = rows[f"{arm}+control"], rows[f"{arm}+project-carry"]
        for a, b in zip(before, after, strict=True):
            require(a["id"] == b["id"], "changed joint request")
            if a["status"] != "ok" or b["status"] != "ok":
                continue
            (left,), (right,) = a["batches"], b["batches"]
            if left["fallback"] or right["fallback"]:
                continue
            require(all(left[k] == right[k] for k in CROSS) and left["strategy"] == arm,
                    "order or proof changed under projection")
            require(left["seeks"] == right["seeks"] + right["frame_advances"],
                    "unattributed seek")
            require(right["project_probes"] == 2, "missing adaptive and shared probes")


def condition(split, phase):
    if phase == "diagnostic":
        return ["--diagnostics"]
    if phase == "cache":
        return ["--warmups", "1", "--runs", "1", "--blocks", "2", "--cache-pair"]
    return ["--warmups", "1", "--runs", "2" if split == "held" else "3", "--blocks", "2"]


def execute(args, record, proof, job):
    split, arm, mode, phase, cap, policies = job
    panel = "frames" if split in ("cold", "joint") else split
    name = f"{split}-{arm}-{mode}-{phase}-{cap}"
    suite = args.work / split
    store = args.work / f"{panel}-{arm}" / "db"
    target = args.output / name
    print(time.strftime("%FT%TZ", time.gmtime()), name, flush=True)
    cmd = [sys.executable, "-Bu", HERE / "trials.py", suite, store, target,
           "--main", args.main, "--release", args.release, "--mode", mode,
           "--policies", *policies, "--timeout", "30", "--cache-mb", "128", "--memory-mb", str(cap),
           *condition(split, phase)]
    subprocess.run(cmd, check=True)
    run, rows = inspect(target)
    require(run["boot_sha256"] == record["boot_sha256"] and run["threads"] == 1
            and run["store"] == proof[panel][arm] and tuple(rows) == policies, "campaign drift")
    require(run["binaries"] == {k: v[mode] for k, v in record["binaries"].items()}, "binary drift")
    manifest = suite / "manifest.json"
    check_fixture(run, rows, json.loads(manifest.read_bytes()), checksum(manifest))
    if phase == "diagnostic":
        check_logs(target, rows)
        if split == "joint":
            check_joint(rows)
    save(args.output / f"{name}.json", summarize(target))
    counts = Counter(sample["status"] for group in rows.values() for sample in group)
    return name, {"counts": counts, "receipt": checksum(target / "complete.json")}


def run(args):
    require(BOOT.is_file() and len(os.sched_getaffinity(0)) == 1, "pin the entire campaign to one Linux CPU")
    for key in list(os.environ):
        if key.startswith(("TL_", "TRIPLELIGHT_")):
            del os.environ[key]
    os.environ["RAYON_NUM_THREADS"] = "1"
    args.output.mkdir()
    args.work.mkdir()
    binaries = {k: {mode: checksum(folder / name) for mode, name in FILES.items()}
                for k, folder in (("main", args.main), ("release", args.release))}
    require(all(binaries["main"][mode] != binaries["release"][mode] for mode in FILES), "identical workers")
    record = dict(format="crj-projection-matrix-v1", boot_sha256=checksum(BOOT), binaries=binaries,
                  cpu=sorted(os.sched_getaffinity(0)), kernel=platform.release(), machine=platform.machine(),
                  baseline=args.baseline, candidate=args.candidate, schedule=list(schedule()))
    save(args.output / "campaign.json", record)
    proof, checked = {}, {}
    for name in ("tiny", "train", "tradeoff", "held", "frames"):
        build_panel(args, name, proof)
    for job in schedule():
        require(checksum(BOOT) == record["boot_sha256"], "reboot before trial")
        name, result = execute(args, record, proof, job)
        checked[name] = result
    for panel, layouts in proof.items():
        for arm, digest in layouts.items():
            path = args.work / f"{panel}-{arm}" / "db"
            require(checksum(path / "MANIFEST") == digest, "store manifest drift")
            receipt = json.loads((args.output / f"build-{panel}-{arm}.json").read_bytes())
            require(layout.receipts(arm, path) == receipt["files"], "store file drift")
    require(checksum(BOOT) == record["boot_sha256"], "reboot at completion")
    save(args.output / "complete.json", dict(campaign=checksum(args.output / "campaign.json"), panels=checked))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    for key in ("main", "release", "work", "output"):
        parser.add_argument(key, type=Path)
    parser.add_argument("baseline")
    parser.add_argument("candidate")
    run(parser.parse_args())
