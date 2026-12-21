#!/usr/bin/env python3
"""Verify the complete key-pair experiment and keep each negative paired observation."""
from collections import Counter, defaultdict
import gzip
from itertools import combinations_with_replacement
import json
from pathlib import Path
from statistics import median
import sys

from check_comparison import digest, require, timings
from check_donor import clipped, paired, traffic, work
from check_prefixes import ARMS as KERNELS
from donor_oracle import compare
from donor_pairs import (ARMS, BOUNDARIES, CERTIFICATES, LIMITS, STREAM, VERSION,
                         add_boundaries, ranked, schedule)
from fixture import fingerprint, literal
import rank_checks


def contract(setup):
    arms = ARMS if setup["version"] == VERSION else STREAM
    if setup["version"] == BOUNDARIES:
        arms = add_boundaries(ARMS)
    if setup["version"] == CERTIFICATES:
        arms = ranked(ARMS)
    require(setup["kind"] == "setup" and setup["version"] in (
            "packed-donor-pairs-v1", "packed-donor-pairs-v2", VERSION, BOUNDARIES, CERTIFICATES) and
            setup["rayon_threads"] == 1 and setup["limits"] == LIMITS and
            setup["arms"] == {k: list(v) for k, v in arms.items()}, "wrong campaign")
    return validate_pairs(setup), arms


def validate_pairs(setup):
    """Check every pair in the supplied ordered degree population."""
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
    return cases


def contrasts(arms):
    for suffix in ("", "-edge"):
        for a in ("AS", "AS-reuse"):
            if a + suffix in arms:
                for left, right in ((a, a+"-carry"), (a, a+"-run"), (a+"-carry", a+"-run")):
                    if left + suffix in arms and right + suffix in arms:
                        yield left + suffix, right + suffix
    for right in arms:
        if right.endswith("-edge"):
            yield right.removesuffix("-edge"), right
        if right.endswith("-rank"):
            yield right.removesuffix("-rank"), right
            if "-run-" in right:
                yield right.replace("-run-", "-"), right


def saved_other(before, after, clipped_frames):
    """Is any non-OSP traffic different after subtracting the verified POS effect?"""
    saved_calls = before["pos.calls"] - after["pos.calls"]
    if not 0 <= saved_calls <= clipped_frames["boundary.frames"]:
        return True
    costs = after.copy()
    costs["pos.bytes"] += clipped_frames["boundary.payload_bytes"]
    costs["pos.calls"] += saved_calls
    return any(before[key] != costs[key] for key in before if not key.startswith("all."))


def pointwise(physical, arms, cases):
    """Keep paired per-question increases as well as aggregate savings."""
    result = {}
    for right, (store, _) in arms.items():
        if not right.endswith(("-edge", "-rank")):
            continue
        controls = (right.rsplit("-", 1)[0], store+"-cursor", "A-cursor")
        for left in dict.fromkeys(controls):
            for unit in ("calls", "bytes"):
                key = "all." + unit
                deltas = [physical[right, i][key] - physical[left, i][key] for i in range(len(cases))]
                result[f"{right}/{left}/{unit}"] = dict(
                    more=sum(d > 0 for d in deltas), fewer=sum(d < 0 for d in deltas),
                    ties=deltas.count(0), delta=sum(deltas), per_query=deltas)
    return result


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
                    variant = arm.removesuffix("-rank")
                    plain = variant.removesuffix("-edge")
                    name = KERNELS[plain.removesuffix("-cursor").replace("-reuse", "")]
                    if "-reuse" in plain:
                        name = name.replace("-words", "-reuse")
                    if plain != variant:
                        name += "-edge"
                    if variant != arm:
                        name += "-rank"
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
    if "AS-run-edge" in arms:
        require(activation["AS-run-edge"] > 0 and totals["AS-run-edge"]["boundary.frames"] > 0,
                "missing endpoint or grouped-read activations")
    if setup["version"] == CERTIFICATES:
        for arm in arms:
            if arm.endswith("-rank"):
                rank_checks.budget(totals[arm], setup["triples"])
        require(totals["AS-run-edge-rank"]["certificate.reused"], "missing replay")
    checks = {}
    other_reads = []
    for left, right in contrasts(arms):
        for i in range(len(cases)):
            tag = f"{left}/{right}/{i}"
            before, after = diagnostics[left, i], diagnostics[right, i]
            endpoints = right == left + "-edge"
            reduction = Counter()
            if right == left + "-rank":
                checks[tag] = rank_checks.compare(before, after)
                hits = after["certificate.reused"]
                reduction.update({"boundary.frames": hits, "boundary.payload_bytes": 22*hits})
            elif endpoints:
                checks[tag] = clipped(before, after, True)
                reduction = after
            else:
                grouped = right.removesuffix("-rank").removesuffix("-edge").endswith("-run")
                checks[tag] = paired(before, after, True, grouped)
            if physical and saved_other(physical[left, i], physical[right, i], reduction):
                other_reads.append(tag)
    observed, ratios = {}, {}
    for (mode, arm, cycle), samples in buckets.items():
        name = f"{mode}/{arm}/{cycle}"
        observed[name] = timings(mode, samples)
        if mode == "ids":
            observed[name]["outside_ns"] = sum(r["wall_ns"] - r["ids_ns"] for r in samples)
        if arm.endswith(("-run", "-edge", "-rank")):
            for base in arms:
                if arm != base:
                    ratios[f"{name}/{base}"] = [
                        median(clocks[mode, arm, cycle, i]) / median(clocks[mode, base, cycle, i])
                        for i in range(len(cases))]
    return dict(queries=len(cases), zero=sum(not c["matches"] for c in cases),
                calls=sum(map(len, buckets.values())), probes=len(diagnostics), totals=totals,
                activated=activation, checks=checks, timings=observed, ratios=ratios,
                pointwise=pointwise(physical, arms, cases),
                changed=sorted(k for k, v in checks.items() if v["changed"]),
                other_reads=other_reads if physical else None)


if __name__ == "__main__":
    with gzip.open(Path(sys.argv[1]), "rt") as source:
        print(json.dumps(verify(map(json.loads, source)), indent=2, sort_keys=True))
