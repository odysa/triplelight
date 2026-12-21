#!/usr/bin/env python3
"""Verify and decompose the fixed source × representation trial."""
from collections import Counter, defaultdict
import json
from pathlib import Path
import re
import sys

import gap_effects
import gap_plan as plan
from check_comparison import (artifacts, check_builds, check_calls, check_frames, check_inputs,
                              events, require)
from plan import FRAME_WINDOWS, LIMITS, STORES


def counters(lines, arm):
    """Distinguish candidate work, validated inputs and successful output delivery."""
    name, policy = plan.POLICIES[arm]
    stats = events("\n".join(lines).encode())
    for line in lines:
        posting = re.fullmatch(r"packed_tail action=(build|hit) shape=(?:dense|sparse) rows=(\d+) "
                               r"bytes=(\d+) direct_frames=\d+", line)
        if posting:
            stats[posting[1] + ".rows"] += int(posting[2])
            stats[posting[1] + ".bytes"] += int(posting[3])
        candidate = re.match(r"packed_(filter|multi) \S+ input_rows=(\d+) ", line)
        if candidate:
            stats["candidate.rows"] += int(candidate[2])
    adaptive = name in ("adaptive", "combined")
    projected = name in ("shared", "combined")
    source = policy["TL_PACKED_SOURCE"]
    transduce = policy["TL_PACKED_GAPS"] == "words"
    direct = policy["TL_PACKED_TAIL"] != "decoded"
    masks, lanes = stats["access.mask_rows"], stats["access.lane_rows"]
    if not direct:
        require(not (masks or lanes), "decoded control projected a column")
    if not adaptive:
        require(not (stats["gap_mask.rows"] or stats["access.gap_frames"]), "gap on V5")
    else:
        require(not stats["frames.direct"] and masks == stats["gap_mask.rows"], "V5 mask on V6")
    if not transduce:
        require(not stats["gap_mask.rows"], "unexpected gap mask")
    if not projected:
        require(not stats["access.references"], "donors on an ordinary store")
    if source == "off":
        require(not lanes, "unexpected projected lane")
    if source not in ("all", "shared"):
        require(not stats["access.shared_frames"], "unexpected shared projection")
    if source == "shared":
        require(not stats["access.gap_frames"], "unexpected local projection")
    # Materialized RDF triples and delivered IDs are disjoint logical
    # costs. The ordinary OSP decoder first materializes donor triples.
    stats["materialized.triple_bytes"] = 24 * (stats["access.decoded_rows"] +
                                               stats["access.donor_decoded_rows"])
    stats["materialized.lane_bytes"] = 8 * lanes
    stats["read.requested_bytes"] = stats["access.payload_bytes"] + stats["access.donor_bytes"]
    return stats


def trace_order():
    return dict.fromkeys((tag["arm"], tag["query"]) for tag in plan.sessions()
                         if plan.POLICIES[tag["arm"]][1])


def check_trace(rows, answers):
    detail, totals = {}, defaultdict(Counter)
    changed = []
    for arm, query in trace_order():
        for cycle in (0, 1):
            row = next(rows)
            require((row["kind"], row["group"], row["arm"], row["query"], row["cycle"]) ==
                    ("trace", query, arm, query, cycle), "wrong diagnostic order or worker")
            require(row["status"] == "ok" and row["typed"] == answers[query], "incorrect diagnostic")
            value = counters(row["events"], arm)
            totals[f"{arm}/{cycle}"].update(value)
            detail[f"{arm}/{cycle}/{query}"] = value
    demand = ("access.frames", "access.payload_bytes", "access.frame_rows", "access.matched_rows",
              "tail.build", "candidate.rows", "frames.target", "frames.visits", "multi.changes")
    for key, value in detail.items():
        arm, cycle, query = key.split("/")
        name, method = arm.split("-")
        if method in ("decoded", "reuse"):
            continue
        baseline = detail.get(f"{name}-decoded/{cycle}/{query}")
        if baseline is not None and any(value[k] != baseline[k] for k in demand):
            changed.append(key)
    # A missing or disabled feature cannot count as an experiment.
    for arm, key in (("control-stream", "access.mask_rows"), ("shared-lane", "access.shared_frames"),
                     ("adaptive-lane", "access.gap_frames"), ("adaptive-words", "gap_mask.rows"),
                     ("combined-words", "access.shared_frames"), ("combined-words", "gap_mask.rows")):
        require(totals[f"{arm}/0"][key] > 0, f"no {key} on {arm}")
    for name in plan.MATRIX:
        require(totals[f"{name}-reuse/1"]["tail.hit"] > 0, f"no retained hit on {name}")
    return dict(probes=len(detail), totals=totals, changed_demand=changed, per_query=detail)


def summarize(manifest, frames, samples):
    require(manifest["version"] == plan.VERSION and manifest["frame_windows"] == FRAME_WINDOWS,
            "wrong lane study")
    require(manifest["builds"] == list(STORES + STORES[::-1]), "different deployment order")
    require(manifest["policies"] == {k: list(v) for k, v in plan.POLICIES.items()}, "different policies")
    require(manifest["evict"] is False or (manifest["evict"] is True and manifest["system"] == "Linux"),
            "wrong residency protocol")
    answers = check_inputs(manifest, plan.extra)
    rows = iter(samples)
    try:
        builds, identities = check_builds(rows, manifest["builds"])
        check_frames(frames, identities)
        calls = check_calls(rows, answers, schedule=plan.sessions, panels=plan.PANELS,
                            evict=manifest["evict"], controls=plan.controls)
        trace = check_trace(rows, answers)
    except StopIteration as exc:
        raise ValueError("incomplete coverage or count") from exc
    require(next(rows, None) is None, "extra records")
    attempts = sum(row["calls"] for row in calls["timings"].values())
    require(attempts == len(list(plan.sessions())) * (LIMITS["runs"] + 1), "call count")
    return dict(commits=manifest["commits"], builds=builds, attempts=attempts, completed=attempts,
                evict=manifest["evict"], **calls, diagnostics=trace,
                interactions=gap_effects.summarize(calls["paired_time_ratios"], manifest["evict"]))


def verify(root):
    data = artifacts(root, ("setup.json", "samples.jsonl", "frames.json"))
    return summarize(json.loads(data["setup.json"]), json.loads(data["frames.json"]),
                     map(json.loads, data["samples.jsonl"].splitlines()))


if __name__ == "__main__":
    print(json.dumps(verify(Path(sys.argv[1])), indent=2, sort_keys=True))
