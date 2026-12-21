"""Audit reversible replay against independent HDT, schedule and capacity predictions."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import re

from ...wdbench.prepare import digest
from . import cycle_dispatch, ordinal_dispatch
from .capture import capture
from .dispatch import SHAPE, check_runs, project
from .relay_dispatch import read_ledger
from .report import RESULTS, lines
from .sink_dispatch import metrics as stages

DIRECTORY = RESULTS / "slots"
REVISION = "ffe1a1bb36a0ca2181c0b148aa0ce309ccdb3839"
POLICIES = ("solo4", "slot4", "slotbits4", "plain4", "suffix4", "meeting",
            "bid4-4", "slot-bid4-4", "slotbits-bid4-4",
            "cycle-priced4", "slot-cycle-priced4", "slotbits-cycle-priced4",
            "sink4", "slot-sink4", "slotbits-sink4",
            "solo1", "slot1", "slotbits1", "plain1", "suffix1")


def baseline(mode):
    if mode.startswith("slot"):
        return mode.split("-", 1)[1] if "-" in mode else "solo"+mode[-1]
    return ordinal_dispatch.scheduler(mode)


def predictions():
    """Check older measured counters against the independent interpreters before reuse."""
    signs = RESULTS / "signs"
    mixed = read_ledger(signs / "runs.jsonl")
    cycle_dispatch.compare(lines(signs / "predictions.jsonl"), mixed)
    path = ordinal_dispatch.DIRECTORY
    raw = read_ledger(path / "runs.jsonl")
    ordinal_dispatch.compare(json.loads((path / "observer.json").read_bytes()), raw)
    return {(r["id"], r["policy"]): r for r in [*mixed["runs"], *raw["runs"]]}


def counters(base):
    return cycle_dispatch.metrics(base) if base in ("cycle-priced4", "bid4-4") else stages(base)


def metrics(mode):
    base = baseline(mode)
    keys = counters(base) + ("input_bytes", "scratch_bytes")
    return keys + (("replay_bytes",) if mode != base else ())


def compare(ledger):
    prior = predictions()
    clean = ledger.copy()
    clean["runs"] = [{k: v for k, v in row.items() if k != "ordered_raw"} for row in ledger["runs"]]
    check_runs(clean, 12, POLICIES, metrics)
    if ledger["revision"] != REVISION:
        raise ValueError("unexpected slot worker")
    worker = {(r["id"], r["policy"]): r for r in ledger["runs"]}
    totals = {mode: Counter() for mode in POLICIES}
    for (key, mode), row in worker.items():
        base = baseline(mode)
        expected = prior[key, base]
        same = worker[key, base]
        if (not re.fullmatch("[a-f0-9]{64}", row["ordered_raw"])
                or row["ordered_raw"] != worker[key, "meeting"]["ordered_raw"]):
            raise ValueError("ordered response mismatch")
        fields = (*SHAPE, *counters(base), "counts", "seeks")
        if any(row[k] != expected[k] for k in fields):
            raise ValueError("schedule changed")
        if (row["input_bytes"] != prior[key, "meeting"]["input_bytes"]
                or row["input_bytes"]+row["scratch_bytes"] != row["peak_bytes"]):
            raise ValueError("memory accounting changed")
        # Exact equalities on the frozen cohort. A later transient peak
        # during verdict materialization could change them on other data.
        release = 8*((row["rows"]+63)//64) if mode.startswith("slot") else 0
        if release:
            if row["replay_bytes"] or row["peak_bytes"]+release != same["peak_bytes"]:
                raise ValueError("slot failed to release the row bitmap")
        elif (row["peak_bytes"] != prior[key, mode]["peak_bytes"]
                or row.get("replay_bytes") != prior[key, mode].get("replay_bytes")):
            raise ValueError("legacy replay allocation changed")
        total = totals[mode]
        total["queries"] += 1
        total["answers"] += row["typed"][0]
        total["released"] += release
        for field in ("events", "edges", "scratch_bytes", "replay_bytes"):
            total[field] += row.get(field, 0)
        total["peak"] = max(total["peak"], row["peak_bytes"])
    return dict(runs=len(worker), totals=totals)


def collect(binary, prefix):
    ledger = project(binary, prefix, REVISION, 12, POLICIES, metrics)
    rows = iter(ledger["runs"])
    for mode in POLICIES:
        raw = prefix.with_name(f"{prefix.name}-{mode}.jsonl").read_bytes()
        if digest(raw) != ledger["inputs"][mode]:
            raise ValueError("attempts changed during projection")
        for attempt in map(json.loads, raw.splitlines()):
            row = next(rows)
            if row["id"] != attempt["id"]:
                raise ValueError("attempt order changed")
            row["ordered_raw"] = attempt["ordered_raw"]
    return ledger


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    private = commands.add_parser("capture")
    for key in ("source", "store", "binary", "private"):
        private.add_argument(key, type=Path)
    pack = commands.add_parser("project")
    pack.add_argument("binary", type=Path)
    pack.add_argument("prefix", type=Path)
    commands.add_parser("report")
    args = parser.parse_args()
    if args.action == "capture":
        os.umask(0o077)
        os.environ["RAYON_NUM_THREADS"] = "2"
        capture(args, POLICIES, ordered=True)
    elif args.action == "project":
        ledger = collect(args.binary, args.prefix)
        compare(ledger)
        rows = ledger.pop("runs")
        for row in [ledger, *rows]:
            print(json.dumps(row, sort_keys=True))
    else:
        data = compare(read_ledger(DIRECTORY / "runs.jsonl"))
        print(json.dumps(data, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
