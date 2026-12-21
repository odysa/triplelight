"""Reconcile staged ordinal tapes with sorted row-order forecasts and blind schedules."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import re

from ...wdbench.prepare import digest
from ..prefixes.capture import reference
from .capture import capture
from .dispatch import SHAPE, check_runs, project
from .relay_dispatch import read_ledger
from .report import RESULTS, lines
from .sink_dispatch import metrics as counters, validate

DIRECTORY = RESULTS / "ordinals"
PILOT = "2ff6a69ced890b21d3d1c9f1f6e54c3b01ab2b25"
OBSERVER = "a717702cf6939c4981499698a1f40297b2b86e82"
POLICIES = ("meeting", "spokes4", "sink4", "solo1", "solo4", "plain1", "plain4", "suffix1", "suffix4")
THRESHOLDS = (256, 65536, 16777216)


def scheduler(mode):
    return "solo"+mode[-1] if mode.startswith(("plain", "suffix")) else mode


def metrics(mode):
    base = scheduler(mode)
    tape = ("replay_bytes",) if mode != base else ()
    return counters(base) + ("input_bytes", "scratch_bytes") + tape


def envelope(rows, pairs, starts, latest, thresholds=THRESHOLDS):
    """Exact tape range over permutations of the fixed pair multiset."""
    if (type(rows) is not int or type(pairs) is not int or not 1 <= pairs <= rows
            or len(starts) != len(thresholds) or len(latest) != len(thresholds)
            or any(type(x) is not int for x in (*starts, *latest))):
        raise ValueError("invalid order statistics")
    previous = mass = delay = 0
    least = rows
    lo = observed = hi = rows
    for boundary, start, last in zip(thresholds, starts, latest, strict=True):
        if boundary >= pairs:
            if start != rows or last != rows:
                raise ValueError("an absent plane must start past the last row")
            continue
        if not boundary+delay <= start <= last < rows:
            raise ValueError("inconsistent first occurrence")
        # Decreasing multiplicities must realize these prefix masses.
        # A balanced integer interval maximizes its minimum and minimizes
        # its maximum, making the neighboring boundary check exact.
        q, r = divmod(last-mass, boundary-previous)
        if not q or q+bool(r) > least:
            raise ValueError("inconsistent leading multiplicities")
        least = q
        delay = start-boundary
        previous, mass = boundary, last
        lo += rows-last
        observed += rows-start
        hi += rows-boundary
    if not pairs-previous <= rows-mass <= least*(pairs-previous):
        raise ValueError("inconsistent remaining multiplicities")
    return dict(minimum=lo, suffix=observed, maximum=hi, plain=4*rows)


def observed(binary, path):
    raw = path.read_bytes()
    cases = []
    for attempt in map(json.loads, raw.splitlines()):
        batch, = [b for b in attempt["batches"] if b["eligible"]]
        if (batch["strategy"] != "observe-order" or batch["fallback"] or batch["reason"] != "eligible"
                or batch["events"] or batch["seeks"] or batch["edges"]):
            raise ValueError("invalid observer")
        if attempt["status"] == "ok":
            if attempt["id_rows"] != attempt["typed"][0]:
                raise ValueError("incomplete observer answer")
        elif "typed" in attempt:
            raise ValueError("unexpected partial answer")
        fields = (*SHAPE, "first_rows", "latest_rows")
        cases.append(dict(id=attempt["id"], status=attempt["status"], typed=attempt.get("typed"),
                          **{k: batch[k] for k in fields}))
    return dict(revision=OBSERVER, worker_sha256=digest(binary.read_bytes()),
                input_sha256=digest(raw), cases=cases)


def forecast(record, forecasts):
    if (set(record) != {"revision", "worker_sha256", "input_sha256", "cases"}
            or record["revision"] != OBSERVER
            or any(not re.fullmatch("[a-f0-9]{64}", record[k]) for k in ("worker_sha256", "input_sha256"))):
        raise ValueError("unexpected observer metadata")
    answers = reference()["answers"]
    estimates = {}
    for row in record["cases"]:
        key = row["id"]
        if (set(row) != {"id", "status", "typed", *SHAPE, "first_rows", "latest_rows"}
                or key not in forecasts or key in estimates
                or any(type(row[k]) is not int or row[k] != forecasts[key][0][k] for k in SHAPE)):
            raise ValueError("unexpected observer coverage")
        if row["status"] == "ok":
            if row["typed"] != answers[key] or type(row["typed"][0]) is not int:
                raise ValueError("observer answer changed")
        elif row["status"] not in ("timeout", "memory_limit") or row["typed"] is not None:
            raise ValueError("unexpected observer failure")
        estimates[key] = envelope(row["rows"], row["pairs"], row["first_rows"], row["latest_rows"])
    if set(estimates) != set(answers):
        raise ValueError("missing observation")
    return estimates


def compare(order, ledger):
    check_runs(ledger, 11, POLICIES, metrics)
    if ledger["revision"] != PILOT:
        raise ValueError("unexpected pilot")
    predictions = validate(lines(RESULTS / "solo" / "predictions.jsonl"), solo=True)
    estimates = forecast(order, predictions)
    worker = {(r["id"], r["policy"]): r for r in ledger["runs"]}
    totals = {m: Counter() for m in POLICIES}
    for (key, mode), row in worker.items():
        base = scheduler(mode)
        meta, proof = predictions[key]
        if (any(row[k] != meta[k] for k in SHAPE)
                or any(row[k] != proof[base][k] for k in counters(base))):
            raise ValueError("independent traversal forecast failed")
        baseline = worker[key, base]
        if (row["input_bytes"] != worker[key, "meeting"]["input_bytes"]
                or row["input_bytes"] < 40*row["rows"]
                or row["scratch_bytes"]+row["input_bytes"] != row["peak_bytes"]):
            raise ValueError("inconsistent memory accounting")
        if mode != base:
            tape = estimates[key][mode[:-1]]
            # A transient peak can in principle shift to the acceptance
            # bitmap. On these measurements growth stayed dominant.
            old = 8*((row["rows"]+63)//64)
            if row["replay_bytes"] != tape or row["peak_bytes"] != baseline["peak_bytes"]-old+tape:
                raise ValueError("observed ordinal charge disagrees")
        counts = totals[mode]
        counts["queries"] += 1
        counts["answers"] += row["typed"][0]
        for field in ("rows", "pairs", "events", "edges", "scratch_bytes", "replay_bytes"):
            counts[field] += row.get(field, 0)
        counts["peak"] = max(counts["peak"], row["peak_bytes"])
    return dict(runs=len(worker), observer_statuses=Counter(r["status"] for r in order["cases"]),
                estimates=estimates, totals=totals)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    private = commands.add_parser("capture")
    for key in ("source", "store", "binary", "private"):
        private.add_argument(key, type=Path)
    private.add_argument("--observe", action="store_true")
    observer = commands.add_parser("observe")
    observer.add_argument("binary", type=Path)
    observer.add_argument("attempts", type=Path)
    pack = commands.add_parser("project")
    pack.add_argument("binary", type=Path)
    pack.add_argument("prefix", type=Path)
    pack.add_argument("observer", type=Path)
    commands.add_parser("report")
    args = parser.parse_args()
    if args.action == "capture":
        os.umask(0o077)
        os.environ["RAYON_NUM_THREADS"] = "2"
        capture(args, ("observe-order",) if args.observe else POLICIES)
    elif args.action == "observe":
        record = observed(args.binary, args.attempts)
        forecast(record, validate(lines(RESULTS / "solo" / "predictions.jsonl"), solo=True))
        print(json.dumps(record, sort_keys=True, indent=2))
    elif args.action == "project":
        ledger = project(args.binary, args.prefix, PILOT, 11, POLICIES, metrics)
        compare(json.loads(args.observer.read_bytes()), ledger)
        rows = ledger.pop("runs")
        for row in [ledger, *rows]:
            print(json.dumps(row, sort_keys=True))
    else:
        data = compare(json.loads((DIRECTORY / "observer.json").read_bytes()),
                       read_ledger(DIRECTORY / "runs.jsonl"))
        print(json.dumps(data, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
