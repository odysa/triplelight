#!/usr/bin/env python3
"""Verify the complete key-pair experiment and keep each negative paired observation."""
from collections import Counter, defaultdict
import gzip
from itertools import combinations_with_replacement
import json
from pathlib import Path
import re
from statistics import median
import sys

from check_comparison import digest, require, timings
from check_donor import paired, work
from check_prefixes import ARMS as KERNELS
from donor_oracle import compare
from donor_pairs import ARMS, LIMITS, STREAM, VERSION, schedule
from fixture import fingerprint, literal

CACHE = re.compile(r"block_cache (\S+) hits=(\d+) misses=(\d+) pread_calls=(\d+) "
                   r"pread_bytes=(\d+) evictions=(\d+)")
SLOTS = ("spo", "sop", "pso", "pos", "osp", "ops", "dictionary.term", "dictionary.id", "quads")


def traffic(lines, osp):
    costs = Counter()
    for name, line in zip(SLOTS, lines, strict=True):
        match = CACHE.fullmatch(line)
        require(match and match[1] == name, "missing or invalid cache slot")
        for field, n in zip(("calls", "bytes"), map(int, match.groups()[3:5]), strict=True):
            if name == "osp":
                require(n == osp["osp." + field], "inconsistent donor trace")
            else:
                costs[name + "." + field] = n
            costs["all." + field] += n
    return costs


def contract(setup):
    arms = ARMS if setup["version"] == VERSION else STREAM
    require(setup["kind"] == "setup" and setup["version"] in (
            "packed-donor-pairs-v1", "packed-donor-pairs-v2", VERSION) and
            setup["rayon_threads"] == 1 and setup["limits"] == LIMITS and
            setup["arms"] == {k: list(v) for k, v in arms.items()}, "wrong campaign")
    compare(setup["files"]["A"], setup["files"]["AS"])
    require(all(digest(setup["binaries"][exe]) for exe in ("triplelight", "wdbench-ids",
                                                            "packed-donors")), "missing binaries")
    degrees = setup["degrees"]
    cases, hashes = setup["cases"], set()
    for case, (a, b) in zip(cases, combinations_with_replacement(range(len(degrees)), 2), strict=True):
        n = case["matches"]
        require((case["left"], case["right"]) == (a, b) and 0 <= n <= min(degrees[a], degrees[b])
                and (a != b or n == degrees[a]), "wrong key population")
        require(case["expected"] == fingerprint(["n"], [[literal(n)]]) and
                digest(case["query_sha256"]), "bad typed oracle")
        hashes.add(case["query_sha256"])
    require(2 <= len(degrees) <= 64 and len(hashes) == len(cases), "invalid pair set")
    return cases, arms


def verify(source):
    rows = iter(source)
    setup = next(rows)
    cases, arms = contract(setup)
    buckets, clocks, diagnostics = defaultdict(list), defaultdict(list), {}
    totals, activation = defaultdict(Counter), Counter()
    physical = {}
    for kind, mode, arm, turn in schedule(arms):
        startup = None
        for cycle in ((0, 1) if kind == "worker" else (0,)):
            for i, case in enumerate(cases):
                row = next(rows)
                tag = kind, mode, arm, turn, cycle, i
                require(tuple(row[k] for k in ("kind", "mode", "arm", "turn", "cycle", "key")) == tag,
                        "wrong query order")
                require(row["status"] == "ok" and row["typed"] == case["expected"],
                        f"incorrect result for {tag}")
                if kind == "worker":
                    value = row[mode + "_ns"]
                    require(row["start"] == 1 and row["startup_ns"] > 0 and 0 < value <= row["wall_ns"]
                            and row["bytes"] and row.get("id_rows", 1) == 1, "bad response")
                    startup = startup or row["startup_ns"]
                    require(row["startup_ns"] == startup, "worker changed")
                    buckets[mode, arm, cycle].append(row)
                    clocks[mode, arm, cycle, i].append(row["wall_ns"] if mode == "http" else value)
                else:
                    name = KERNELS[arm.removesuffix("-cursor").replace("-reuse", "")]
                    if arm.startswith("AS-reuse"):
                        name = name.replace("-words", "-reuse")
                    stats = work(row["events"], name, True)
                    if setup["version"] != "packed-donor-pairs-v1":
                        physical[arm, i] = traffic(row["cache"], stats)
                        totals[arm].update(physical[arm, i])
                    if arm.endswith("-cursor"):
                        require(not any(k.startswith("access.") for k in stats), "cursor used packed path")
                    if stats["run.calls"]:
                        activation[arm] += 1
                    diagnostics[arm, i] = stats
                    totals[arm].update(stats)
    require(next(rows) == {"kind": "complete", "failures": 0} and next(rows, None) is None,
            "unexpected completion")
    require(activation["AS-run"] > 0, "no grouped reads")
    checks = {}
    other_reads = []
    comparisons = [(left, right) for a in ("AS", "AS-reuse") if a in arms
                   for left, right in ((a, a+"-carry"), (a, a+"-run"), (a+"-carry", a+"-run"))]
    for left, right in comparisons:
        for i in range(len(cases)):
            checks[f"{left}/{right}/{i}"] = paired(diagnostics[left, i], diagnostics[right, i],
                                                  True, right.endswith("-run"))
            if physical and any(physical[left, i][key] != physical[right, i][key]
                                for key in physical[left, i] if not key.startswith("all.")):
                other_reads.append(f"{left}/{right}/{i}")
    observed, ratios = {}, {}
    for (mode, arm, cycle), samples in buckets.items():
        name = f"{mode}/{arm}/{cycle}"
        observed[name] = timings(mode, samples)
        if mode == "ids":
            observed[name]["outside_ns"] = sum(r["wall_ns"] - r["ids_ns"] for r in samples)
        if arm.endswith("-run"):
            for base in arms:
                if arm != base:
                    ratios[f"{name}/{base}"] = [
                        median(clocks[mode, arm, cycle, i]) / median(clocks[mode, base, cycle, i])
                        for i in range(len(cases))]
    return dict(queries=len(cases), zero=sum(not c["matches"] for c in cases),
                calls=sum(map(len, buckets.values())), probes=len(diagnostics), totals=totals,
                activated=activation, checks=checks, timings=observed, ratios=ratios,
                changed=sorted(k for k, v in checks.items() if v["changed"]),
                other_reads=other_reads if physical else None)


if __name__ == "__main__":
    with gzip.open(Path(sys.argv[1]), "rt") as source:
        print(json.dumps(verify(map(json.loads, source)), indent=2, sort_keys=True))
