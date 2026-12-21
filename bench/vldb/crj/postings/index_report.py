"""Replay every sign-index attempt against independent bag and work predictions."""
import argparse
from collections import defaultdict
import json
from pathlib import Path
from statistics import median

from .index_capture import DIRECTORY, EXTRA, INDEX, POLICIES, REVISION
from .sign_capture import CLOCKS, blocks
from .sign_cases import CASES, signatures
from .sign_index import CONTROLS, estimate
from .sign_report import audit, check, check_source, is_count


def validate(row, request, bag, prediction):
    plan, work = prediction
    extensions = set()
    if row["status"] == "ok":
        extensions.update(EXTRA)
        if request[1] in CONTROLS:
            extensions.update(INDEX)
    subset = {k: v for k, v in row.items() if k not in extensions}
    if not check(subset, request, bag, plan):
        return False
    if not all(k in row and is_count(row[k]) for k in extensions):
        raise ValueError(f"missing or invalid sign-index fields {request}")
    if any(row.get(k, 0) != work[k] for k in (*INDEX, "marked_labels")):
        raise ValueError(f"incorrect number of covered, selected or marked labels {request}")
    if (row.get("sign_prefix_ns", 0)+row["mark_ns"] > row["replay_ns"]
            or row["group_ns"]+row["replay_ns"]+row["retention_ns"] > row["filter_ns"]):
        raise ValueError(f"overlapping sign, marking or retention clocks {request}")
    return True


def verify(meta, rows):
    check_source(meta, REVISION)
    answers = signatures()
    plans = {(case, arm): estimate(weights, arm) for case, weights in CASES.items() for arm in POLICIES}
    failures, orders, work, times = [], {}, {}, defaultdict(list)
    schedule = ((block, arm, case) for block, arms, keys in blocks(POLICIES)
                for arm in arms for case in keys)
    for row, request in zip(rows, schedule, strict=True):
        block, arm, case = request
        if not validate(row, request, answers[case], plans[case, arm]):
            failures.append(row)
            continue
        fixed = ("events", "edges", "seeks", "rounds", "ordered_raw", "peak_bytes", "peak_reserved_bytes")
        invariant = {key: row[key] for key in fixed}
        if invariant != work.setdefault(case, invariant):
            raise ValueError(f"changed traversal, order or peak reservation {request}")
        if block:
            times[case, arm].append(row)
        elif row["demand_sha256"] != orders.setdefault(case, row["demand_sha256"]):
            raise ValueError(f"demand, events or proofs reordered {request}")
    summary = dict(host=meta["host"], attempts=len(rows), verified=len(rows)-len(failures), failures=failures)
    if failures:
        return summary
    structure, medians = {}, {}
    for case in CASES:
        structure[case], medians[case] = {}, {}
        for arm in POLICIES:
            structure[case][arm] = plans[case, arm][1]
            clocks = (*CLOCKS, "ids_ns", "mark_ns", "retention_ns")
            if arm != "linked":
                clocks += ("sign_prefix_ns",)
            samples = times[case, arm]
            medians[case][arm] = {k: median(s[k] for s in samples) for k in clocks}
            medians[case][arm]["replay_and_retention_ns"] = median(
                s["replay_ns"]+s["retention_ns"] for s in samples)
    totals = {arm: {k: sum(cells[arm][k] for cells in structure.values())
                    for k in structure[case][arm]} for arm in POLICIES}
    return dict(**summary, audit_attempts=len(orders)*len(POLICIES),
                diagnostics_per_cell=len(samples), structure=structure,
                once_per_shape=totals, diagnostic_medians=medians, invariants=work)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", type=Path, nargs="?", default=DIRECTORY / "runs.jsonl")
    args = parser.parse_args()
    header, *records = audit.lines(args.runs)
    print(json.dumps(verify(header, records), sort_keys=True, indent=2))
