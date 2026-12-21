"""Separate exact byte effects from descriptive one-pass timing and donor read accounting."""

import argparse
from collections import Counter
import json
from pathlib import Path

from audit_layout import audit
from layout_grid import FROZEN, MATRIX, SWITCHES, require
from layout_reader import PERMS
from audit import archive, unpack
from peers import parse
from yago_cases import encoded


def interactions(builds):
    """Sum-to-total Möbius expansion of positive savings, including negative interactions."""
    savings = {}
    for key in MATRIX[1:]:
        measured = builds["base"]["bytes"] - builds[key]["bytes"]
        subset = sum(v for k, v in savings.items() if set(k) < set(key))
        savings[key] = measured - subset
    return savings


def effects(builds):
    contrasts = {}
    for bit, key in enumerate(SWITCHES):
        pairs = []
        for i, left in enumerate(MATRIX):
            j = i | (1 << bit)
            if i == j:
                continue
            right = MATRIX[j]
            a, b = builds[left], builds[right]
            pairs.append(dict(left=left, right=right, bytes_saved=a["bytes"] - b["bytes"],
                              ingest_ratio=round(a["elapsed_ns"] / b["elapsed_ns"], 6),
                              peak_rss_delta=b["rss"] - a["rss"],
                              peak_workspace_delta=b["workspace"] - a["workspace"]))
        contrasts[key] = pairs
    return contrasts


def evidence(event, target, files, usage):
    metrics = event["metrics"]
    store, scratch, loader = metrics["store"], metrics["scratch"], metrics["load"]
    total = store["logical"]
    return dict(bytes=total, bytes_per_triple=round(total / target["rows"], 7),
                elapsed_ns=loader["elapsed_ns"], rss=loader["peak_rss"], workspace=scratch["allocated"],
                temporary=scratch["temporary"], sampled_excess=max(0, scratch["allocated"] - store["allocated"]),
                triples_per_s=round(target["rows"] * 1e9 / loader["elapsed_ns"], 3),
                by_file={k: v["bytes"] for k, v in metrics["snapshot"].items()},
                gap_lanes=sum(files[n]["gaps"] for n in PERMS),
                dictionary_lanes=sum(files[n]["codes"] for n in PERMS), sharing=usage)


def analyze(data):
    validated = audit(data)
    report = dict(status=Counter(), graphs={})
    for scale in FROZEN:
        panel = data["panels"][scale]
        target = panel["target"]
        builds, failures, terms = {}, {}, {}
        for event in panel["builds"]:
            arm = event["arm"]
            report["status"][event["status"]] += 1
            if event["status"] != "ok":
                failures[arm] = event["status"]
                continue
            files, usage = validated[scale][arm]
            key = event["metrics"]["snapshot"]["dictionary.unified"]["sha256"]
            terms[key] = files["dictionary.unified"]
            builds[arm] = evidence(event, target, files, usage)
        result = dict(attempts=len(panel["builds"]), failures=failures, rows=target["rows"], terms=target["terms"],
                      dictionaries=terms, contiguous=len(target["intervals"]), builds=builds)
        if set(MATRIX) <= builds.keys():
            result.update(interactions=interactions(builds), effects=effects(builds))
        report["graphs"][scale] = result
    return report


def material(data):
    """Deterministic physical measurements for a new complete load independent of timing."""
    audit(data)
    result = {}
    for scale, panel in data["panels"].items():
        require(all(e["status"] == "ok" for e in panel["builds"]), "incomplete rebuild")
        snapshots = {e["arm"]: e["metrics"]["snapshot"] for e in panel["builds"]}
        result[scale] = dict(target=panel["target"], files=panel["files"], snapshots=snapshots,
                             export=panel["export"]["native"])
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("report", type=Path)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--pack", type=Path, help="write an audit archive and a report from a new run")
    modes.add_argument("--compare", type=Path, help="verify physical equality to a published archive")
    args = parser.parse_args()
    data = parse(args.source.read_bytes()) if args.pack or args.compare else unpack(args.source)
    if args.compare:
        original = unpack(args.compare)
        require(material(original) == material(data), "physical reconstruction differs")
        data = original
    report = analyze(data)
    if args.pack:
        archive(data, args.pack)
        with args.report.open("xb") as out:
            out.write(encoded(report))
    else:
        require(report == json.loads(args.report.read_bytes()) and encoded(report) == args.report.read_bytes(),
                "published report differs")
    print(report["status"])


if __name__ == "__main__":
    main()
