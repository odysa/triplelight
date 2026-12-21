#!/usr/bin/env python3
"""Recover both exploratory and final local frontier receipts without timing claims."""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from check_trials import inspect
from frame_metrics import compare
from replay_campaign import check_fixture, check_logs, fixture, unpack
from trials import checksum, require

sys.path.insert(0, str(Path(__file__).resolve().parent / "reference"))
from frame_review import bundle

BUILDS = {"candidate1": ("ids",), "candidate2": ("ids", "http")}
SPLITS = ("frames", "frontiers")
COUNTERS = ("peak_bytes", "frontier_sorted", "frontier_hashed", "frontier_slots", "root_questions",
            "root_bounds", "root_members", "bracket_hits", "bracket_misses", "rank_checks", "rank_hits",
            "rank_misses")


def policies(build):
    plans = ["", "+ordered", "+bracket", "+both"]
    if build == "candidate2":
        plans.extend(("+rank", "+limited", "+adaptive"))
    return ["main", "disabled", "frame-control",
            *[p + q for p in ("frame-meeting", "frame-carry") for q in plans]]


def observations(rows):
    """Keep unsuccessful requests too. Clocks and OS high-water marks may differ."""
    return {(arm, item["id"]): (item["status"], item.get("typed"), [
        {k: v for k, v in d.items() if not k.endswith("_ns")} for d in item["batches"]])
        for arm, samples in rows.items() for item in samples}


def summarize(rows, controls):
    """An underfunded control cannot excuse a changed sequence of proofs."""
    result = {}
    for arm, records in rows.items():
        issues, counts, totals = {}, Counter(), Counter()
        for sample in records:
            key = sample["id"]
            state = sample["status"]
            if state == "ok" and arm.startswith("frame-"):
                d, = sample["batches"]
                if d["fallback"]:
                    state = "fallback"
                else:
                    compare(controls[key], d, arm.removeprefix("frame-").split("+")[0])
                    counts["ordered"] += 1
                    totals.update({k: d[k] for k in COUNTERS if k in d})
            counts[state] += 1
            if state != "ok":
                issues[key] = state
        result[arm] = dict(counts=counts, issues=issues, completed_totals=totals)
    return result


def review(root, tmp):
    ledger = json.loads((root / "ledger.json").read_bytes())
    require(ledger["format"] == "crj-frontiers-local-v1", "unknown ledger")
    names = {f"{build}-{split}-{mode}-{cap}" for build, modes in BUILDS.items()
             for mode in modes for split in SPLITS for cap in (32, 1)}
    require(names == ledger["fixtures"].keys(), "incomplete ledger")
    shared, observed, result = {}, {}, {}
    for split in SPLITS:
        directory = tmp / split
        reference = fixture(directory, dict(split=split))
        digest = checksum(directory / "manifest.json")
        for build, modes in BUILDS.items():
            for mode in modes:
                for cap in (32, 1):
                    name = f"{build}-{split}-{mode}-{cap}"
                    location = tmp / name
                    unpack(root / name, location)
                    require(checksum(location / "complete.json") == ledger["fixtures"][name],
                            "changed trial receipt")
                    run, rows = inspect(location)
                    require(run["mode"] == mode and run["diagnostics"] and run["threads"] == 1
                            and run["cache_mib"] == 32 and run["memory_mib"] == cap
                            and list(rows) == policies(build), "wrong configuration")
                    require(run["binaries"]["release"] == ledger["builds"][build]["binaries"][mode]
                            and shared.setdefault(split, run["store"]) == run["store"], "mixed workers or stores")
                    check_logs(location, rows)
                    check_fixture(run, rows, reference, digest)
                    if cap == 32:
                        controls = {r["id"]: r["batches"][0] for r in rows["frame-control"]
                                    if r["status"] == "ok" and not r["batches"][0]["fallback"]}
                        require(controls.keys() == run["query_sha256"].keys(), "missing full-budget reference")
                    details = observations(rows)
                    require(observed.setdefault((split, build, cap), details) == details,
                            "work or answer changed across interfaces")
                    result[name] = summarize(rows, controls)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--source", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory() as folder:
        print(json.dumps(dict(scalars=bundle(args.root / "local", args.source),
                              smoke=review(args.root / "smoke", Path(folder))), indent=2))
