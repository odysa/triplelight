#!/usr/bin/env python3
"""Recheck the gap trial, both temporal orders and measured file locality."""
import argparse
from collections import Counter
from hashlib import sha256
import gzip
import json
from math import isclose
from pathlib import Path
from statistics import median
from uuid import UUID

import arm_order
import check_gap
from check_comparison import artifacts, require
import gap_effects
import gap_geometry
import gap_plan
from plan import MODES
import same_boot

CANDIDATE = "56d5f2d2a071756247fef8316c9167bc8484cd70"
SEAL = {
    "setup.json": "dc3420d5916235f23bf13f4ba4f4f1baaa6370944a6e9eba8d61e9d456466e5f",
    "samples.jsonl": "c9edb5afd9df8fbd4a1ba84527fab12d41563617474dd3fea50572ed011da0d9",
    "frames.json": same_boot.SEALS["integrated"]["frames.json"],
}
PUBLIC = {**SEAL, "setup.json": "e30b94c97c32048b03b4069c90ad8085e7c87ecad919bd5083036706b5d27b48"}
GEOMETRY = "0fc9cd655f897e0fdd48b6af114e7614607eb793fdfa56325005149d344592c4"


def inventory(rows):
    return {r["arm"]: r["files"] for r in rows if r["kind"] == "build"}


def publish(source, directory, work):
    require((source / "status").read_bytes() == b"complete\n" and
            json.loads((source / "complete.json").read_bytes()) == SEAL, "wrong capture")
    study = artifacts(source, SEAL)
    boot = json.loads(study["setup.json"])["boot"].encode()
    require(study["setup.json"].count(boot) == 1, "ambiguous boot token")
    alias = str(UUID(bytes=sha256(boot).digest()[:16], version=4)).encode()
    study["setup.json"] = study["setup.json"].replace(boot, alias)
    require(sha256(study["setup.json"]).hexdigest() == PUBLIC["setup.json"], "bad public metadata")
    files = inventory(map(json.loads, study["samples.jsonl"].splitlines()))
    geometry = gap_geometry.capture(work, files)
    payload = json.dumps(geometry, separators=(",", ":")).encode()
    require(sha256(payload).hexdigest() == GEOMETRY, "different physical audit")
    directory.mkdir()
    for name, data in (*study.items(), ("geometry.json", payload)):
        if name in ("samples.jsonl", "geometry.json"):
            data = gzip.compress(data, mtime=0)
            name += ".gz"
        (directory / name).write_bytes(data)
    same_boot.write(directory / "complete.json", PUBLIC)


def same_session(root, setup, files):
    """Pin all original study bytes, including its independently built stores."""
    directory = root / "integrated"
    seal = {**same_boot.SEALS["integrated"], "setup.json": same_boot.PUBLIC["integrated"]}
    require(json.loads((directory / "complete.json").read_bytes()) == seal, "wrong control")
    control = artifacts(directory, seal)
    previous = json.loads(control["setup.json"])
    require(setup["commits"] == dict(main=same_boot.SOURCES["main"], candidate=CANDIDATE)
            and setup["system"] == "Linux" and setup["evict"] is True, "wrong build or platform")
    for key in ("boot", "kernel", "host", "triples", "source_sha256",
                "limits", "rayon_threads", "stats", "builds", "frame_windows"):
        require(setup[key] == previous[key], f"different {key}")
    require(previous["query_sha256"].items() <= setup["query_sha256"].items()
            and previous["binaries"]["main"] == setup["binaries"]["main"]
            and files == inventory(map(json.loads, control["samples.jsonl"].splitlines())),
            "control files or common queries changed")


def interactions(rows, checked):
    """Recompute pooled effects from raw arm clocks and expose reversals."""
    cells = arm_order.aggregate(rows)
    result = {}
    queries, arms = gap_plan.PANELS["cross"]
    for mode in MODES:
        for phase in ("cold", "warm"):
            for query in queries:
                by_turn = [{arm: cells[mode, "cross", phase, query, arm, turn][1] for arm in arms}
                           for turn in (0, 1)]
                times = {arm: median(x[arm] for x in by_turn) for arm in arms}
                pooled = gap_effects.per_query(times)
                a, b = map(gap_effects.per_query, by_turn)
                for name, value in pooled.items():
                    key = f"{mode}/{phase}/{name}"
                    reported = checked["interactions"][key]["per_query"][query]
                    require(isclose(reported, value, rel_tol=1e-12), "pooled interaction changed")
                    result[f"{key}/{query}"] = dict(
                        pooled=value, first=a[name], reversed=b[name],
                        reversal=min(a[name], b[name]) < 1 < max(a[name], b[name]))
    return result


def matched_work(checked):
    """Keep the six crossed queries separate from the four sensitivity checks."""
    traces = checked["diagnostics"]["per_query"]
    output = {}
    for panel, (queries, arms) in gap_plan.PANELS.items():
        for arm in arms:
            if not gap_plan.POLICIES[arm][1]:
                continue
            for cycle in (0, 1):
                total = Counter()
                for query in queries:
                    total.update(traces[f"{arm}/{cycle}/{query}"])
                output[f"{panel}/{arm}/{cycle}"] = total
    return output


def check(root, details=None, replica=None):
    directory = root / "gap"
    require({p.name for p in directory.iterdir()} ==
            {"setup.json", "complete.json", "frames.json", "samples.jsonl.gz", "geometry.json.gz"}
            and json.loads((directory / "complete.json").read_bytes()) == PUBLIC, "bad public record")
    data = artifacts(directory, PUBLIC)
    setup = json.loads(data["setup.json"])
    rows = list(map(json.loads, data["samples.jsonl"].splitlines()))
    files = inventory(rows)
    same_session(root, setup, files)
    checked = check_gap.summarize(setup, json.loads(data["frames.json"]), rows)
    turns = arm_order.summarize(rows, checked)
    effects = interactions(rows, checked)
    work = matched_work(checked)
    raw = gzip.decompress((directory / "geometry.json.gz").read_bytes())
    require(sha256(raw).hexdigest() == GEOMETRY, "changed physical audit")
    record = json.loads(raw)
    if replica:
        require(gap_geometry.capture(replica, files) == record, "different decoded replica")
    locality = gap_geometry.analyze(record, files)
    for name, arm in (("adaptive", "adaptive-words"), ("combined", "combined-words")):
        sparse = locality[f"{name}/observed"]["sparse"]
        measured = checked["diagnostics"]["per_query"][f"{arm}/0/16-sparse-pair"]
        require(sparse["frames"] == measured["access.frames"] and
                sparse["pos_bytes"] == measured["access.payload_bytes"] and
                not (sparse["donor_calls"] or measured["access.references"]),
                "sparse keys disagree with the diagnostic")
    workers = {r["ordinal"]: r["resident_bytes"] for r in rows if r["kind"] == "query"}
    require(not any(workers.values()), "changed cache population")
    if details:
        details.mkdir()
        for name, obj in (("gap", checked), ("turns", turns), ("interactions", effects),
                          ("matched-work", work), ("profile", arm_order.profile(rows)),
                          ("locality", locality)):
            same_boot.write(details / (name + ".json"), obj)
    return dict(records=Counter(r["kind"] for r in rows),
                completed=Counter(r["mode"] for r in rows if r["kind"] == "query"),
                zero_resident_workers=len(workers),
                demand_changes=checked["diagnostics"]["changed_demand"],
                alternative_reversals=sum(v["alternative_reversals"] for v in turns.values()),
                outcomes=sum((v["counts"] for v in turns.values()), Counter()),
                interactions=len(effects), effect_reversals=sum(x["reversal"] for x in effects.values()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--details", type=Path, help="write the complete analysis in a fresh directory")
    parser.add_argument("--replica", type=Path, help="decode file-identical WORK/{0..4}/db stores")
    parser.add_argument("--package-from", type=Path, help="package the private gap trial and replica")
    args = parser.parse_args()
    if args.package_from:
        if not args.replica:
            parser.error("--package-from needs --replica")
        publish(args.package_from, args.archive / "gap", args.replica)
    print(json.dumps(check(args.archive, args.details, None if args.package_from else args.replica),
                     indent=2, sort_keys=True))
