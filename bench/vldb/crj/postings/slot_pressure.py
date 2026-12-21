"""Verify both sides of each predicted whole-MiB admission boundary."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import re

from ...wdbench.prepare import digest
from ..prefixes.capture import LARGE
from .capture import capture
from .dispatch import SHAPE, PROBES
from .relay_dispatch import read_ledger
from .slot_dispatch import DIRECTORY, REVISION, compare

MIB = 1 << 20
MODES = ("solo4", "slot4", "slotbits4", "suffix4", "plain4")
COMMON = (729, 731, 728)
COUNTS = (*SHAPE, *PROBES, "input_bytes", "scratch_bytes", "events", "edges", "rounds")


def design(ledger):
    compare(ledger)
    control = {row["policy"]: row for row in ledger["runs"] if row["id"] == LARGE}
    budgets = {b: list(MODES) for b in COMMON}
    for mode in MODES:
        first = (control[mode]["peak_bytes"]+MIB-1)//MIB
        for budget in (first-1, first):
            modes = budgets.setdefault(budget, [])
            if mode not in modes:
                modes.append(mode)
    return control, budgets


def project(prefix, budgets):
    for budget, modes in budgets.items():
        for mode in modes:
            data = (prefix / str(budget) / f"probe-{mode}.jsonl").read_bytes()
            sample = json.loads(data)
            batch, = sample["batches"]
            if (sample["id"] != LARGE or sample["start"] != 1 or batch["strategy"] != mode
                    or batch["eligible"] is not True or batch["predicate_known"] is not True
                    or batch["inverse"] is not False or batch["plus"] is not True
                    or (sample.get("typed") and sample["typed"][0] != sample["id_rows"])):
                raise ValueError("invalid pressure attempt")
            yield dict(memory_mib=budget, policy=mode, input_sha256=digest(data),
                       status=sample["status"], typed=sample.get("typed"), ordered_raw=sample.get("ordered_raw"),
                       reason=batch["reason"], fallback=batch["fallback"],
                       **{k: batch[k] for k in COUNTS})


def verify(ledger, records):
    control, budgets = design(ledger)
    expected = [(budget, mode) for budget, modes in budgets.items() for mode in modes]
    statuses = {mode: Counter() for mode in MODES}
    fields = {"memory_mib", "policy", "input_sha256", "status", "typed", "ordered_raw", "reason", "fallback", *COUNTS}
    boundaries = {}
    for record, (budget, mode) in zip(records, expected, strict=True):
        ref = control[mode]
        threshold = (ref["peak_bytes"]+MIB-1)//MIB
        boundaries[mode] = threshold
        if (set(record) != fields or record["policy"] != mode or record["memory_mib"] != budget
                or type(record["memory_mib"]) is not int or not re.fullmatch("[0-9a-f]{64}", record["input_sha256"])
                or any(type(record[k]) is not int or not 0 <= record[k] <= ref[k] for k in COUNTS)
                or record["input_bytes"] != ref["input_bytes"] or record["rows"] != ref["rows"]
                or record["peak_bytes"] > budget*MIB or record["scratch_bytes"]+record["input_bytes"] != record["peak_bytes"]
                or record["seeks"] != record["events"] or record["edges"] > record["events"]):
            raise ValueError("invalid budget or counters")
        success = record["status"] == "ok"
        if success:
            if (record["typed"] != ref["typed"] or type(record["typed"][0]) is not int
                    or record["ordered_raw"] != ref["ordered_raw"]):
                raise ValueError("changed answer on budgeted replay")
        elif (record["status"] not in ("timeout", "memory_limit") or record["typed"] is not None
              or record["ordered_raw"] is not None):
            raise ValueError("failed attempt must have no answer")
        if budget >= threshold:
            if (not success or record["fallback"] is not False or record["reason"] != "eligible"
                    or any(record[k] != ref[k] for k in COUNTS)):
                raise ValueError("unexpected failure at predicted fit")
        elif record["fallback"] is not True or record["reason"] != "capacity":
            raise ValueError("expected a capacity fallback")
        statuses[mode][record["status"]] += 1
    return dict(query=LARGE, revision=REVISION, attempts=len(expected), threshold_mib=boundaries, statuses=statuses)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    private = commands.add_parser("capture")
    for key in ("source", "store", "binary", "private"):
        private.add_argument(key, type=Path)
    pack = commands.add_parser("project")
    pack.add_argument("binary", type=Path)
    pack.add_argument("private", type=Path)
    parser.add_argument("--panel", type=Path, default=DIRECTORY / "runs.jsonl")
    commands.add_parser("report")
    args = parser.parse_args()
    ledger = read_ledger(args.panel)
    if args.action == "capture":
        os.umask(0o077)
        os.environ["RAYON_NUM_THREADS"] = "2"
        args.private.mkdir(mode=0o700)
        for budget, modes in design(ledger)[1].items():
            run = argparse.Namespace(**(vars(args) | {"private": args.private / str(budget)}))
            capture(run, modes, memory_mb=budget, selected=[LARGE], ordered=True)
    elif args.action == "project":
        if digest(args.binary.read_bytes()) != ledger["worker_sha256"]:
            raise ValueError("different binary from the 1 GiB controls")
        runs = list(project(args.private, design(ledger)[1]))
        verify(ledger, runs)
        for run in runs:
            print(json.dumps(run, sort_keys=True))
    else:
        runs = map(json.loads, (DIRECTORY / "pressure.jsonl").read_bytes().splitlines())
        print(json.dumps(verify(ledger, runs), sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
