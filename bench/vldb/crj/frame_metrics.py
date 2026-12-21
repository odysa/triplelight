"""Audit matched physical access without accepting timing as evidence of equality."""
from collections import Counter
import re

from trials import FRAME_POLICIES, require

LOGICAL = ("v", "strategy", "eligible", "reason", "rows", "sources", "targets", "pairs", "plus",
           "inverse", "predicate_known", "events", "edges", "rounds", "counts", "fallback", "pruned_edges",
           "gap_hits", "walk_hits", "trace_omitted")
FRAME = ("frame_resumes", "frame_advances", "frame_ends", "direct_rounds", "root_questions",
         "root_bounds", "root_members")
LANES = ("lane_reads", "lane_seeks", "lane_advances", "lane_members")
PROJECTED = ("project", "project-carry")
PROJECTIONS = ("project_probes", "project_plain", "project_gap", "project_shared", "project_fallback")
COMBINED = ("meeting", "packed", "carry", *PROJECTED)


def check_work(batch, policy, *, ordered):
    """The supplied workers use eager paired rounds and IDs below u64::MAX."""
    d = batch
    require(policy in (*FRAME_POLICIES, "off"), "unknown physical access")
    require(d["strategy"] == "meeting" and d["eligible"] is True and d["fallback"] is False
            and d["reason"] == "eligible", "not a completed meeting")
    packed = policy in ("packed", "carry", *PROJECTED)
    counters = ("events", "edges", "seeks", "rounds", "counts", "peak_bytes", "probe_ns", "scheduler_ns")
    for key in counters + FRAME + LANES:
        if (key in FRAME and policy == "off") or (key in LANES and not packed):
            require(key not in d, "unexpected work counters")
        else:
            require(type(d.get(key)) is int and d[key] >= 0, "invalid " + key)
    if policy in PROJECTED:
        require(all(type(d.get(k)) is int and d[k] >= 0 for k in PROJECTIONS), "invalid projection counters")
        probes = d["project_probes"]
        accepted = sum(d[k] for k in PROJECTIONS[1:-1])
        attempted = accepted + d["project_fallback"]
        require(probes <= 2 and (probes or not attempted) and accepted <= d["lane_seeks"]
                and attempted <= d["lane_reads"] and (probes < 2 or attempted == d["lane_reads"]),
                "projection accounting")
    else:
        require(not set(PROJECTIONS).intersection(d), "unexpected projection counters")
    reads = d["seeks"] + d.get("frame_advances", 0)
    require(d["events"] == 2 * d["rounds"] == reads and d["edges"] <= reads,
            "physical and logical work disagree")
    if ordered:
        require(policy != "off" and re.fullmatch("[a-f0-9]{64}", d.get("demand_sha256", "")),
                "missing traversal identity")
    else:
        require("demand_sha256" not in d, "unexpected traversal identity")
    if policy == "off":
        return
    require(d["frame_ends"] <= d["frame_advances"] <= d["frame_resumes"] <= d["edges"]
            and d["frame_ends"] <= d["events"] - d["edges"], "continuation accounting")
    require(d["root_bounds"] + d["root_members"] <= d["root_questions"] <= d["edges"],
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
    bound = 2 * 24576 if policy in PROJECTED else 8192 if policy in ("packed", "carry") else 0
    require(0 <= extra <= bound, "unexpected charge")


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
            policy = arm.removeprefix("frame-") if arm.startswith("frame-") else "off"
            require(len(batches) == 1, "expected exactly one traversal")
            batch = batches[0]
            if batch["fallback"]:
                summary["fallback"] += 1
                continue
            check_work(batch, policy, ordered=policy != "off")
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
