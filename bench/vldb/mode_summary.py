#!/usr/bin/env python3
"""Validate and summarize complete paired modes.py experiments.

    python3 bench/vldb/mode_summary.py bench/watdiv first.json second.json \
        --reference bench/results/vldb-wave22/modes-watdiv-sf100.json

Each report is a separate comparison. In a chain B must be the next A.
An optional reference may come from a different boot. Only the snapshot,
query hashes and typed answers are taken from it. No timings cross boots.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import re
import statistics

from run_queries import load_queries


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(value):
    return isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value)


def validate(data, hashes):
    require(data["query_sha256"] == hashes and data["queries"].keys() == hashes.keys(),
            "query bytes or suite membership changed")
    require(digest(data["manifest_sha256"]), "invalid snapshot hash")
    answers = {}
    for name, row in data["queries"].items():
        n, fingerprint = row["answer"]
        require(type(n) is int and n >= 0 and digest(fingerprint), f"invalid answer for {name}")
        prior = answers.setdefault(hashes[name], (n, fingerprint))
        require(prior == (n, fingerprint), f"repeated query disagrees for {name}")
    return data["manifest_sha256"], answers


def median(start, runs):
    timed, warm = start["timed_ms"], start["warmup_ms"]
    require(len(warm) == 2 and len(timed) == runs and runs > 0, "different sample counts")
    require(all(math.isfinite(x) and x > 0 for x in timed + warm), "invalid elapsed time")
    result = statistics.median(timed)
    require(result == start["median_ms"], "median disagrees with samples")
    return result


def summarize(data):
    require(data["boot"], "paired reports require a boot ID")
    samples = next(iter(data["queries"].values()))
    modes = [k for k in ("http", "owned", "ids") if k in samples]
    require(modes and data["binaries"].keys() == {"A", "B"}, "need two versions and at least one mode")
    runs = len(samples[modes[0]]["A"][0]["timed_ms"])
    for binary in data["binaries"].values():
        for mode in modes:
            exe = "triplelight" if mode == "http" else "examples/embedded_bench"
            require(digest(binary[exe]), f"missing {exe} hash")
    result = {}
    for name, row in data["queries"].items():
        require(set(row) == {"answer", *modes}, f"different modes for {name}")
        result[name] = {}
        for mode in modes:
            by_label = row[mode]
            require(by_label.keys() == {"A", "B"} and all(len(s) == 2 for s in by_label.values()),
                    f"missing paired start at {name}/{mode}")
            result[name][mode] = [statistics.mean(median(start, runs) for start in by_label[k]) for k in "AB"]
    return result


def chain(reports, hashes, reference=None):
    require(hashes and reports, "empty experiment")
    identity = validate(reference if reference is not None else reports[0], hashes)
    previous = None
    results = []
    for data in reports:
        require(validate(data, hashes) == identity, "snapshot or typed answer changed")
        if previous is not None:
            require(previous["binaries"]["B"] == data["binaries"]["A"], "broken binary chain")
            for field in ["boot", "kernel", "stats", "cache_mib"]:
                require(previous[field] == data[field], f"{field} changed during experiment")
        results.append(summarize(data))
        previous = data
    return results


def table(rows, data):
    modes = next(iter(rows.values())).keys()
    yield "| Query | Rows | " + " | ".join(modes) + " |"
    yield "|---|---:|" + "---:|" * len(modes)

    def pair(a, b):
        return f"{a:.3f} → {b:.3f}"

    for q, row in rows.items():
        answers = data["queries"][q]["answer"][0]
        yield f"| {q} | {answers:,} | " + " | ".join(pair(*row[m]) for m in modes) + " |"
    sums = [pair(*map(sum, zip(*(row[m] for row in rows.values())))) for m in modes]
    yield "| Sum | | " + " | ".join(sums) + " |"


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    cli.add_argument("suite", help="query directory or synthetic suite")
    cli.add_argument("report", nargs="+", type=Path)
    cli.add_argument("--reference", type=Path, help="optional previously checked modes.py report")
    args = cli.parse_args()
    reports = [json.loads(path.read_text()) for path in args.report]
    expected = json.loads(args.reference.read_text()) if args.reference else None
    inputs = {n: hashlib.sha256(q.encode()).hexdigest() for n, q in load_queries(args.suite)}
    for path, rows, data in zip(args.report, chain(reports, inputs, expected), reports):
        print(f"\n### {path.stem}\n")
        for line in table(rows, data):
            print(line)
