#!/usr/bin/env python3
"""Validate layout identities and paired query coverage, then summarize latencies."""

import argparse
from collections import defaultdict
import csv
import gzip
import itertools
import json
from pathlib import Path
import sys


def receipts(path):
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt") as source:
        for line in source:
            yield json.loads(line)


def summarize(builds, rows, groups):
    layouts = {(row["suite"], row["variant"]): (row["source_sha256"], row["files"]["pos"]["sha256"])
               for row in builds if row["status"] == "ok"}
    cases = {}
    binaries = {}
    seen = set()
    arms = defaultdict(set)
    times = defaultdict(list)
    for row in rows:
        label, mode, arm = row["label"], row["mode"], row["arm"]
        query, stage, run = row["query"], row["stage"], row["round"]
        key = label, mode, arm, query, stage, run
        if key in seen:
            raise ValueError(f"duplicate query receipt {key}")
        seen.add(key)
        if layouts[label, arm.partition("@")[0]] != (row["source_sha256"], row["pos_sha256"]):
            raise ValueError(f"wrong layout for {key}")
        if binaries.setdefault(mode, row["binary_sha256"]) != row["binary_sha256"]:
            raise ValueError(f"mixed executable hashes for {mode}")
        answer = row["expected_sha256"], row["expected_count"]
        case = row["kind"], row["query_sha256"], answer
        if cases.setdefault((label, query), case) != case:
            raise ValueError(f"query or expected answer drift for {key}")
        if row["status"] != "ok" or answer != (row.get("actual_sha256"), row.get("actual_count")):
            raise ValueError(f"failed answer check for {key}")
        if row["start"] != 1 or mode == "ids" and row["id_rows"] != row["actual_count"]:
            raise ValueError(f"wrong worker start or ID count for {key}")
        arms[label].add(arm)
        times[label, mode, arm, stage].append(row[f"{mode}_ns"])
    # These paired plots require all trials. Raw receipts retain a failed trial
    # even if it prevents an aggregate from being published.
    for label, variants in arms.items():
        expected = itertools.product([label], ["http", "ids"], variants, range(groups * 5),
                                     ["fresh", "repeat"], [0, 1])
        if {key for key in seen if key[0] == label} != set(expected):
            raise ValueError(f"incomplete query coverage for {label}")
    if not times:
        raise ValueError("no query records")
    for key, values in sorted(times.items()):
        values.sort()
        n = len(values)
        ranks = [values[(q * n - 1) // 100] for q in (50, 95, 99)]
        yield (*key, n, *ranks, sum(values), round(1e9 * n / sum(values), 2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("builds", type=Path)
    parser.add_argument("results", nargs="+", type=Path)
    parser.add_argument("--groups", type=int, default=12)
    args = parser.parse_args()
    records = itertools.chain.from_iterable(receipts(path) for path in args.results)
    table = list(summarize(receipts(args.builds), records, args.groups))
    output = csv.writer(sys.stdout, lineterminator="\n")
    output.writerow(["label", "mode", "arm", "stage", "n", "p50_ns", "p95_ns", "p99_ns",
                     "total_ns", "serial_service_per_s"])
    output.writerows(table)


if __name__ == "__main__":
    main()
