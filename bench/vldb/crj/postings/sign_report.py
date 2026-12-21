"""Verify signed prefix choices before summarizing structural units and diagnostic clocks."""
import argparse
from collections import defaultdict
import json
from pathlib import Path
from statistics import median

from . import linked_dispatch as audit
from .sign_cases import CASES, fixture, signatures
from .sign_capture import CLOCKS, COUNTERS, DIRECTORY, POLICIES, PREFIX, REVISION, blocks, source
from .sign_prefix import predict


def is_count(value):
    return type(value) is int and value >= 0


def check_source(meta, revision=REVISION, cases=CASES):
    expected = source(*fixture(cases), revision)
    hashes = {"worker_sha256", "builder_sha256"}
    if meta.get("host") == "gcp-diagnostic":
        hashes.add("boot_sha256")
    if (set(meta) != set(expected) | hashes | {"host", "system", "machine"}
            or meta["host"] not in ("shared-host", "gcp-diagnostic")
            or not all(audit.signature(meta[k]) for k in hashes)
            or any(type(meta[k]) is not type(v) or meta[k] != v for k, v in expected.items())
            or not all(type(meta[k]) is str and meta[k] for k in ("system", "machine"))):
        raise ValueError("unrecognized source")


def check(row, expected, answer, plan, cases=CASES):
    block, arm, key = expected
    fields = {"block", "arm", "id", "status", "start", "peak_reserved_bytes"}
    if (not is_count(row["block"]) or row["block"] != block or row["arm"] != arm or row["id"] != key
            or not is_count(row["start"]) or not is_count(row["peak_reserved_bytes"])):
        raise ValueError("misordered or missing attempt")
    if row["status"] != "ok":
        if set(row) != fields or not isinstance(row["status"], str):
            raise ValueError("unrecognized failure")
        return False
    fields |= {"typed", "ordered_raw", "ids_ns", *CLOCKS, *COUNTERS}
    if arm not in ("linked", "negative"):
        fields.update(PREFIX)
    if not block:
        fields.add("demand_sha256")
    numbers = fields - {"id", "arm", "status", "typed", "ordered_raw", "demand_sha256", "complement"}
    if (set(row) != fields or not all(is_count(row[k]) for k in numbers)
            or row["start"] != 1 or row["typed"] != answer or not is_count(row["typed"][0])
            or not audit.signature(row["ordered_raw"]) or not block and not audit.signature(row["demand_sha256"])
            or row["rows"] != sum(map(abs, cases[key])) or row["pairs"] != len(cases[key])
            or row["retained_rows"] != answer[0] or row["replay_bytes"]
            or row["peak_bytes"] > row["peak_reserved_bytes"] or row["edges"] > row["events"]
            or not row.get("sign_prefix_ns", 0) <= row["replay_ns"] <= row["filter_ns"] <= row["ids_ns"]
            or row["group_ns"] > row["filter_ns"]):
        raise ValueError(f"invalid planted result {expected}")
    if (row["complement"] is not plan.complement or row["marked_rows"] != plan.marks
            or tuple(row.get(k, 0) for k in PREFIX[:3]) != plan[:3]):
        raise ValueError(f"prefix differs from the completion oracle {expected}")
    return True


def verify(meta, rows):
    check_source(meta)
    answers = signatures()
    plans = {(key, arm): predict(weights, arm) for key, weights in CASES.items() for arm in POLICIES}
    failures, work, audit_orders, clocks = [], {}, {}, defaultdict(list)
    expected = ((b, arm, key) for b, order, keys in blocks() for arm in order for key in keys)
    for row, (block, arm, key) in zip(rows, expected, strict=True):
        if not check(row, (block, arm, key), answers[key], plans[key, arm]):
            failures.append(row)
            continue
        counters = tuple(row[k] for k in ("events", "edges", "seeks", "rounds", "ordered_raw"))
        if counters != work.setdefault(key, counters):
            raise ValueError(f"work or response order differs for {key}")
        if block == 0:
            if row["demand_sha256"] != audit_orders.setdefault(key, row["demand_sha256"]):
                raise ValueError(f"logged demand, event or proof order differs for {key}")
        else:
            clocks[key, arm].append(row)
    summary = dict(host=meta["host"], attempts=len(rows), verified=len(rows)-len(failures), failures=failures)
    if failures:
        return summary
    structure, timing = {}, {}
    for key in CASES:
        structure[key], timing[key] = {}, {}
        full = plans[key, "minority"]
        for arm in POLICIES:
            plan = plans[key, arm]
            units = plan.labels+plan.marks
            structure[key][arm] = dict(inspected=plan.labels, marked=plan.marks, units=units,
                                       delta=units-full.labels-full.marks, complement=plan.complement)
            samples = clocks[key, arm]
            metrics = (*CLOCKS, "ids_ns") if arm == "linked" else (*CLOCKS, "ids_ns", "sign_prefix_ns")
            timing[key][arm] = {k: median(s[k] for s in samples) for k in metrics}
    totals = {arm: {unit: sum(cells[arm][unit] for cells in structure.values())
                    for unit in ("inspected", "marked", "units", "delta")} for arm in POLICIES}
    return dict(**summary, audit_attempts=len(audit_orders)*len(POLICIES), diagnostics_per_cell=len(samples),
                structure=structure, once_per_shape=totals, diagnostic_medians=timing)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", type=Path, nargs="?", default=DIRECTORY / "runs.jsonl")
    args = parser.parse_args()
    header, *records = audit.lines(args.runs)
    print(json.dumps(verify(header, records), sort_keys=True, indent=2))
