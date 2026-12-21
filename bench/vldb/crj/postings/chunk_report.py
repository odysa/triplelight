"""Verify all deployed chunk strategies and both fixed-sign comparators."""
import argparse
from collections import defaultdict
from fractions import Fraction
import json
from pathlib import Path
from statistics import median

from . import chunk_model, sign_index
from .chunk_capture import CASES, DIRECTORY, EXTRA, INDEX, OBSERVED, POLICIES, PROBES, REVISION, WEIGHED
from .sign_capture import CLOCKS, PREFIX, blocks
from .sign_cases import signatures
from .sign_report import audit, check, check_source, is_count


def prediction(weights, arm):
    if arm in WEIGHED:
        return chunk_model.estimate(weights, "certified" if arm == "retain" else arm)
    if arm == "negative":
        plan, cost = sign_index.estimate(tuple(-w for w in weights), "linked")
        return plan._replace(complement=True), cost
    return sign_index.estimate(weights, "bitmap" if arm == "stride" else arm)


def validate(row, request, bag, plan, cost):
    arm = request[1]
    fields = set(EXTRA) if row["status"] == "ok" else set()
    if fields and arm not in ("linked", "negative"):
        fields.update(INDEX)
    if fields and arm in WEIGHED:
        fields.update(PROBES)
    if not all(k in row and is_count(row[k]) for k in fields):
        raise ValueError(f"missing count or clock {request}")
    normalized = {k: v for k, v in row.items() if k not in fields}
    if fields and arm in WEIGHED:
        for observed, key in zip(OBSERVED, PREFIX, strict=True):
            if key in row or observed not in row:
                raise ValueError(f"ambiguous prefix versus lower bound {request}")
            normalized[key] = normalized.pop(observed)
    if not check(normalized, request, bag, plan, CASES):
        return False
    if any(row[k] != cost[k] for k in fields - {"mark_ns", "retention_ns"}):
        raise ValueError(f"inconsistent head or weight counts {request}")
    if (normalized.get("sign_prefix_ns", 0)+row["mark_ns"] > row["replay_ns"]
            or row["group_ns"]+row["replay_ns"]+row["retention_ns"] > row["filter_ns"]):
        raise ValueError(f"overlapping clocks {request}")
    return True


def structure(predictions):
    cases = {}
    for name in CASES:
        controls = [predictions[name, a][1]["total"] for a in ("linked", "negative")]
        best = min(controls)
        cells = {}
        for arm in POLICIES:
            plan, model = predictions[name, arm]
            if arm in WEIGHED and model["oracle"] != best:
                raise ValueError("offline comparator disagrees with the fixed-sign traces")
            cells[arm] = dict(**model, complement=plan.complement, ratio=str(Fraction(model["total"], best)))
        cases[name] = dict(best=best, arms=cells)
    return cases


def contrasts(medians):
    """Classify changes by shape. Compare the full paired clock, not sums of stage medians."""
    changes = {}
    comparisons = (("bitmap", "stride"), ("stride", "anchored"), ("anchored", "priced"),
                   ("priced", "certified"), ("certified", "retain"), ("linked", "retain"))
    for control, candidate in comparisons:
        arms = changes[f"{control}_to_{candidate}"] = {}
        for clock in ("replay_ns", "retention_ns", "replay_and_retention_ns"):
            delta = {name: m[candidate][clock]-m[control][clock] for name, m in medians.items()}
            arms[clock] = dict(lower=sum(x < 0 for x in delta.values()), tied=sum(x == 0 for x in delta.values()),
                               higher={name: v for name, v in delta.items() if v > 0})
    return changes


def verify(header, rows):
    check_source(header, REVISION, CASES)
    answers = signatures(CASES)
    plans = {(name, arm): prediction(weights, arm) for name, weights in CASES.items() for arm in POLICIES}
    expected = ((block, arm, name) for block, arms, names in blocks(POLICIES, CASES)
                for arm in arms for name in names)
    fixed = ("events", "edges", "seeks", "rounds", "ordered_raw", "peak_bytes", "peak_reserved_bytes")
    invariant, order, times, failures = {}, {}, defaultdict(list), []
    for row, request in zip(rows, expected, strict=True):
        block, arm, name = request
        if not validate(row, request, answers[name], *plans[name, arm]):
            failures.append(row)
            continue
        evidence = {k: row[k] for k in fixed}
        if invariant.setdefault(name, evidence) != evidence:
            raise ValueError(f"changed traversal, answer order or memory {request}")
        if block:
            times[name, arm].append(row)
        elif order.setdefault(name, row["demand_sha256"]) != row["demand_sha256"]:
            raise ValueError(f"changed order of demands, events or proofs {request}")
    summary = dict(host=header["host"], attempts=len(rows), verified=len(rows)-len(failures), failures=failures)
    if failures:
        return summary
    modeled = structure(plans)
    medians = {}
    for name in CASES:
        medians[name] = {}
        for arm in POLICIES:
            samples = times[name, arm]
            clocks = (*CLOCKS, "ids_ns", "mark_ns", "retention_ns")
            if arm in WEIGHED:
                clocks += ("weight_ns",)
            elif arm in ("bitmap", "stride"):
                clocks += ("sign_prefix_ns",)
            medians[name][arm] = {k: median(r[k] for r in samples) for k in clocks}
            medians[name][arm]["replay_and_retention_ns"] = median(
                r["replay_ns"]+r["retention_ns"] for r in samples)
    totals = {}
    for arm in POLICIES:
        cases = [c["arms"][arm] for c in modeled.values()]
        reads = "weight_reads" if arm in WEIGHED else "weights"
        totals[arm] = {k: sum(c[k] for c in cases) for k in ("marked_labels", "marked_rows", "total")}
        totals[arm].update(weight_reads=sum(c[reads] for c in cases),
                           weight_chunks=sum(c.get("weight_chunks", 0) for c in cases))
    best = sum(c["best"] for c in modeled.values())
    return dict(**summary, audit_attempts=len(order)*len(POLICIES), diagnostics_per_cell=len(samples),
                structure=modeled, once_per_shape=totals, best_per_shape=best,
                invariants=invariant, diagnostic_medians=medians, diagnostic_changes=contrasts(medians))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", type=Path, nargs="?", default=DIRECTORY / "runs.jsonl")
    args = parser.parse_args()
    header, *records = audit.lines(args.runs)
    print(json.dumps(verify(header, records), sort_keys=True, indent=2))
