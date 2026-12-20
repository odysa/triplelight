"""Audit matched physical access without accepting timing as evidence of equality."""
from collections import Counter
import re

from trials import FRAME_POLICIES, FRONTIERS, require

LOGICAL = ("v", "strategy", "eligible", "reason", "rows", "sources", "targets", "pairs", "plus",
           "inverse", "predicate_known", "events", "edges", "rounds", "counts", "fallback", "pruned_edges",
           "gap_hits", "walk_hits", "trace_omitted")
FRAME = ("frame_resumes", "frame_advances", "frame_ends", "direct_rounds", "root_questions",
         "root_bounds", "root_members")
LANES = ("lane_reads", "lane_seeks", "lane_advances", "lane_members")
DIRECTORY = ("ordered", "both", "limited", "rank", "adaptive")
LIMITED = ("limited", "adaptive")
RANKED = ("rank", "adaptive")
RANK_FIELDS = ("rank_checks", "rank_hits", "rank_misses")
COMBINED = ("meeting", "packed", "carry")


def check_frontier(d, selected):
    fields = ("frontier_sorted", "frontier_hashed", "frontier_slots", "bracket_hits", "bracket_misses")
    if "frontier" not in d:
        optional = (*fields, *RANK_FIELDS, "frontier_capacity")
        require(selected == "hash" and not any(k in d for k in optional), "missing frontier diagnostic")
        return
    require(selected == d["frontier"] and selected in ("hash", *FRONTIERS),
            "wrong frontier")
    require(all(type(d.get(k)) is int and d[k] >= 0 for k in fields), "invalid frontier counters")
    require(d["frontier_sorted"] + d["frontier_hashed"] <= d["edges"]
            and 4 * d["frontier_hashed"] <= 3 * d["frontier_slots"], "invalid frontier occupancy")
    if "frontier_capacity" in d or selected in (*LIMITED, *RANKED):
        require(type(d.get("frontier_capacity")) is int
                and d["frontier_sorted"] + d["frontier_hashed"] <= d["frontier_capacity"],
                "unallocated discoveries")
    if selected not in DIRECTORY:
        require(d["frontier_sorted"] == 0, "unrequested ordered run")
    if selected in ("ordered", "hash"):
        require(d["bracket_hits"] + d["bracket_misses"] == 0, "unexpected bracketing")


def check_rank(d):
    if d.get("frontier") in RANKED:
        require(all(type(d.get(k)) is int and d[k] >= 0 for k in RANK_FIELDS),
                "invalid rank counters")
        require(d["rank_checks"] == d["root_questions"] - d["root_bounds"]
                - d["bracket_hits"] - d["bracket_misses"], "rank checks")
        require(d["rank_misses"] + d["rank_hits"] + d["root_members"] <= d["rank_checks"],
                "unearned certificate")
    else:
        require(not any(k in d for k in RANK_FIELDS), "unexpected rank counters")


def check_work(batch, policy, *, ordered, frontier="hash"):
    """The supplied workers use eager paired rounds and IDs below u64::MAX."""
    d = batch
    require(policy in (*FRAME_POLICIES, "off"), "unknown physical access")
    require(d["strategy"] == "meeting" and d["eligible"] is True and d["fallback"] is False
            and d["reason"] == "eligible", "not a completed meeting")
    packed = policy in ("packed", "carry")
    counters = ("events", "edges", "seeks", "rounds", "counts", "peak_bytes", "probe_ns", "scheduler_ns")
    for key in counters + FRAME + LANES:
        if (key in FRAME and policy == "off") or (key in LANES and not packed):
            require(key not in d, "unexpected work counters")
        else:
            require(type(d.get(key)) is int and d[key] >= 0, "invalid " + key)
    reads = d["seeks"] + d.get("frame_advances", 0)
    require(d["events"] == 2 * d["rounds"] == reads and d["edges"] <= reads,
            "physical and logical work disagree")
    if ordered:
        require(policy != "off" and re.fullmatch("[a-f0-9]{64}", d.get("demand_sha256", "")),
                "missing traversal identity")
    else:
        require("demand_sha256" not in d, "unexpected traversal identity")
    check_frontier(d, frontier)
    check_rank(d)
    if policy == "off":
        return
    require(d["frame_ends"] <= d["frame_advances"] <= d["frame_resumes"] <= d["edges"]
            and d["frame_ends"] <= d["events"] - d["edges"], "continuation accounting")
    require(d["root_bounds"] + d["root_members"] + d.get("bracket_hits", 0)
            + d.get("bracket_misses", 0) <= d["root_questions"] <= d["edges"],
            "root membership accounting")
    require(d["direct_rounds"] == (d["rounds"] if policy in ("direct", *COMBINED) else 0),
            "direct hit ablation")
    if policy not in ("advance", *COMBINED):
        require(d["frame_resumes"] == 0, "unexpected frame advance")
    if policy not in ("range", *COMBINED):
        require(d["root_questions"] == 0, "unexpected root lookup")
    if packed:
        require(d["lane_reads"] <= d["seeks"] and d["lane_seeks"] <= d["seeks"]
                and d["lane_members"] <= d["root_members"]
                and d["lane_advances"] <= d["frame_advances"], "packed work accounting")


def compare(control, candidate, policy):
    require(all(control[k] == candidate[k] for k in LOGICAL), "changed logical demand")
    require(control["seeks"] == candidate["seeks"] + candidate.get("frame_advances", 0),
            "unaccounted seek")
    if "demand_sha256" in control and "demand_sha256" in candidate:
        require(control["demand_sha256"] == candidate["demand_sha256"], "changed order or proof")
    extra = candidate["peak_bytes"] - control["peak_bytes"]
    if "frontier" in control and policy != "off":
        require(control["frontier_sorted"] + control["frontier_hashed"]
                == candidate["frontier_sorted"] + candidate["frontier_hashed"], "changed discovery count")
        require(candidate["frontier_slots"] <= control["frontier_slots"], "additional hash slots")
    lane = 8192 if policy in ("packed", "carry") else 0
    if "frontier_capacity" in control and policy != "off":
        if candidate.get("frontier") not in LIMITED:
            require(control["frontier_capacity"] == candidate["frontier_capacity"],
                    "unexpected vector growth")
    if candidate.get("frontier") in DIRECTORY:
        # Each side grows by doubling and never recycles in paired meeting.
        # At a rehash, at most the final slots plus an old half-size
        # buffer can coexist. Only the hash directory and lanes differ
        # unless the lower growth step changed the record capacity.
        slots = control["frontier_slots"]
        if candidate.get("frontier") in LIMITED and control["frontier_capacity"] != candidate["frontier_capacity"]:
            # A lower charge may also cover a smaller vector. Both
            # buffers coexist, and the growth factor is at least 1.5.
            # A 16-byte arrival costs at most 24 bytes per final slot
            # under doubling and ceil(16 * 5/3) = 27 after a retry.
            require(-6 * slots - 24 * control["frontier_capacity"] <= extra
                    <= lane + 2 * slots + 27 * candidate["frontier_capacity"], "unexplained growth charge")
        else:
            require(-6 * slots <= extra <= lane + 2 * slots, "unexplained directory charge")
    else:
        require(0 <= extra <= lane, "unexpected charge")


def check_fixture(run, rows):
    """Keep failures and fallback but exclude them from traversal comparisons."""
    require(run["diagnostics"] and "frame-control" in rows, "missing control")
    cases = {}
    summary = Counter()
    for arm, samples in rows.items():
        for row in samples:
            batches = row.get("batches", [])
            if arm in ("main", "disabled"):
                require(not batches, "diagnostics leaked into baseline")
            if row["status"] != "ok":
                summary[row["status"]] += 1
                continue
            if arm in ("main", "disabled"):
                continue
            config = arm.removeprefix("frame-") if arm.startswith("frame-") else "off"
            policy, _, frontier = config.partition("+")
            require(len(batches) == 1, "expected exactly one traversal")
            batch = batches[0]
            if batch["fallback"]:
                summary["fallback"] += 1
                continue
            check_work(batch, policy, ordered=policy != "off", frontier=frontier or "hash")
            cases.setdefault(row["id"], {})[arm] = (batch, policy)
    for records in cases.values():
        if "frame-control" not in records:
            summary["unpaired"] += len(records)
            continue
        control, _ = records["frame-control"]
        for d, policy in records.values():
            compare(control, d, policy)
            if policy != "off":
                summary["ordered"] += 1
    return summary


if __name__ == "__main__":
    import argparse
    import json
    from pathlib import Path

    from check_trials import inspect
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    print(json.dumps(check_fixture(*inspect(parser.parse_args().root)), indent=2))
