#!/usr/bin/env python3
"""Recompute capped pilot optima and link the checked outputs to repeated builds."""

import argparse
from collections import Counter
import csv
from pathlib import Path
from statistics import median
import sys

if __package__:
    from .pos_pareto import KINDS, dynamic, load
    from .pos_query_summary import receipts
    from .verify_frames import check
else:
    from pos_pareto import KINDS, dynamic, load
    from pos_query_summary import receipts
    from verify_frames import check


ARMS = ("direct", "cap500", "cap1000")
LIMITS = (0, 250, 500, 750, 1000, 1500, 2000)
SUITES = ("bsbm", "grid", "interleaved", "lubm", "offset", "single", "wide")
SCANS = ("pos_reads", "pos_bytes", "osp_reads", "osp_bytes")


def validate_plan(build, costs):
    plan = build["plan"]
    n = plan["blocks"]
    limit = build["calls_per_k"]
    key = build["suite"], "all" if build["adaptive"] == "all" else "v5"
    check(plan["cap"] == n * limit // 1000 and plan["calls"] <= plan["cap"], "cap exceeded")
    check(plan["magic"] == ("RDFPOS10" if key[1] == "all" else "RDFPOS09"), "wrong POS version")
    check(plan["rate"] == build["reads_per_k"] == 1000 and plan["calls_per_k"] == limit,
          "unexpected planner controls")
    check(sum(plan[k] for k in KINDS) == n and n == (build["rows"] + 255) // 256, "incomplete plan")
    check(plan["stored"] + 36 * n + 56 == build["files"]["pos"]["bytes"], "wrong POS file size")
    score = 1000 * (2 * plan["stored"] + plan["source"])
    check(score == plan["cost"] == plan["optimum"] == costs[key][plan["cap"]], "wrong plan cost")
    expected = [n, plan["stored"], plan["calls"], plan["source"]]
    check(len(plan["scans"]) == 6, "missing POS probe")
    for i, row in enumerate(plan["scans"]):
        check((row["gap"], int(row["pass"])) == ((0, 128, 65535)[i // 2], i % 2), "probe order drift")
        check([int(row[k]) for k in SCANS] == ([0] * 4 if i % 2 else expected), "probe cost drift")
        check(row["sha256"] == plan["scans"][0]["sha256"], "probe answer drift")


def verified_builds(root):
    costs = {key: dynamic(list(frames.values()), 1000)
             for key, frames in load(root / "cap-options.csv.gz").items()}
    prior = {(r["suite"], r["variant"]): r["files"] for r in receipts(root / "slice-builds.jsonl")}
    checks = {}
    for build in receipts(root / "cap-builds.jsonl.gz"):
        suite, arm = build["suite"], build["variant"]
        key = build["phase"], suite, arm
        check(key not in checks and build["status"] == build["oracle"]["status"] == "ok", "build failure")
        checks[key] = build
        compare = build["oracle"]["comparisons"]
        check([r["order"] for r in compare] == ["spo", "osp", "pos", "pso"]
              and all(r["full"] and r["checked_rows"] == build["rows"] == 65537 for r in compare),
              "incomplete independent row comparison")
        if build["share"] == "cap":
            validate_plan(build, costs)
        else:
            check(prior[suite, arm] == build["files"], "legacy control wire drift")
    arms = ["v5", "all", "slice", "capV5", *[f"cap{k}" for k in LIMITS]]
    complete = {("final", suite, arm) for suite in SUITES for arm in arms}
    check(set(checks) == complete | {("preflight", "bsbm", arm) for arm in arms}, "incomplete pilot")
    for arm in arms:
        check(checks["preflight", "bsbm", arm]["files"] == checks["final", "bsbm", arm]["files"],
              "different preflight bytes")
    return {(s, a): b for (phase, s, a), b in checks.items() if phase == "final"}


def run(root):
    checked = verified_builds(root)
    pairs = list(receipts(root / "cap-pairs.jsonl.gz"))
    check(Counter((r["suite"], r["variant"]) for r in pairs) ==
          Counter({(s, a): 6 for s in SUITES for a in ARMS}), "missing paired trials")
    for run in pairs:
        match = checked[run["suite"], "slice" if run["variant"] == "direct" else run["variant"]]
        check(run["status"] == "ok" and all(run[k] == match[k] for k in ("boot_sha256", "binary_sha256", "files")),
              "paired output or platform drift")
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["suite", "variant", "bytes_per_triple", "triples_per_s", "median_cpu_ms",
                     "median_peak_rss_bytes", "median_peak_temporary_bytes"])
    for suite in SUITES:
        trials = [row for row in pairs if row["suite"] == suite]
        expected = []
        for b in range(len(ARMS)):
            rotated = ARMS[b:] + ARMS[:b]
            expected.extend((b, a) for a in rotated + rotated[::-1])
        check([(r["block"], r["variant"]) for r in trials] == expected, "reordered trials")
        for arm in ARMS:
            rows = [r for r in trials if r["variant"] == arm]
            writer.writerow([suite, arm, rows[0]["bytes_per_triple"], 65537 / median(r["wall_s"] for r in rows),
                             1000 * median(r["cpu_s"] for r in rows),
                             median(r["peak_rss_bytes"] for r in rows),
                             median(r["peak_temporary_bytes"] for r in rows)])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    run(parser.parse_args().root)
