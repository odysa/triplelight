"""Check blind scheduling against frozen demands, physical reads and typed HDT answers."""
import argparse
from collections import Counter
from dataclasses import fields
from functools import partial
import json
import os
from pathlib import Path

from ..oracle.graph import pairs
from .capture import capture
from .check import Transcript
from .dispatch import SHAPE, check_runs, project
from .model import run as control
from .relay_dispatch import read_ledger
from .report import RESULTS, lines
from .sink import Counters, run
from .spoke_dispatch import MODES as CONTROLS, metrics as basic_metrics, validate as fixed
from .wdbench import wdbench

REVISION = "87cae88ea6e894e8087413adf04b22248e0c39c9"
WIDTHS = {"sink1": 1, "sink4": 4}
MODES = (*WIDTHS, *CONTROLS)
SOLO_REVISION = "8f6589ac10023674618aa41445c0376ec1982805"
SOLO = {"solo1": 1, "solo4": 4}
SOLO_MODES = (*SOLO, *MODES)
MAPPING = dict(sink_frames="visits", sink_live="live", sink_components="rounds",
               sink_cycles="cycle_rounds", sink_roles="events", sink_max_roles="max_roots",
               sink_max_members="max_scc", sink_max_depth="max_depth")


def metrics(mode):
    return basic_metrics(mode) + (() if mode in CONTROLS else tuple(MAPPING))


def replay(graph, obj, *, solo=False, **_):
    audit = Transcript(obj, graph)
    rows = pairs(obj["pairs"])
    if not audit.meeting or audit.advance or len(rows) != len(set(rows)):
        raise ValueError("expected the original first-distinct meeting batch")
    memo = control(graph, rows, obj["plus"], obj["inverse"], meeting=True, advance=False, audit=audit)
    predictions = {}
    for mode, width in (SOLO if solo else WIDTHS).items():
        c, answers = run(graph, rows, obj["plus"], obj["inverse"], width, solo=solo)
        if answers != memo.answers:
            raise ArithmeticError("sink answers differ from meeting")
        predictions[mode] = vars(c)
    return dict(pairs=len(rows), memo=memo.stats(), positive=sum(memo.answers.values()),
                predictions=predictions)


def validate_counts(c, pairs, positive, width, ceiling, solo):
    if (set(c) != {f.name for f in fields(Counters)}
            or any(type(v) is not int or v < 0 for v in c.values())):
        raise ValueError("invalid sink fields")
    rounds, cycles, visits = c["rounds"], c["cycle_rounds"], c["visits"]
    if (not cycles <= rounds <= min(ceiling, c["events"])
            or not pairs+(cycles if solo else rounds) <= visits <= pairs*(pairs+rounds)
            or not 1 <= c["max_depth"] <= pairs
            or not int(rounds > 0) <= c["max_scc"] <= pairs
            or (cycles > 0) != (c["max_scc"] > 1)
            or not rounds+cycles <= c["scc_members"] <= rounds+cycles*(c["max_scc"]-1)
            or not 2*int(rounds > 0) <= c["max_roots"] <= 2*c["max_scc"]
            or not 2*rounds+cycles <= c["events"] <= min(2*c["scc_members"], rounds*c["max_roots"])
            or c["edges"] > c["events"] or c["live"] > c["citation_miss"]
            or not c["rect_no"] <= c["sealed"] <= pairs-positive
            or not c["rect_yes"] <= c["relayed"] == c["citation_yes"] <= positive
            or not c["citation_miss"]+c["citation_no"]+c["citation_yes"] == c["probes"]
            <= visits*width*(width+2)):
        raise ValueError("inconsistent sink schedule")


def validate(records, solo=False):
    control_cases = fixed(lines(RESULTS / "spokes" / "predictions.jsonl"))
    prior = validate(lines(RESULTS / "sink" / "predictions.jsonl")) if solo else {}
    modes = SOLO if solo else WIDTHS
    index = {}
    for row, ref in zip(records, control_cases.values(), strict=True):
        if (set(row) != set(ref)
                or any(row[k] != v or type(row[k]) is not type(v) for k, v in ref.items()
                       if k not in ("reader_requests", "predictions"))
                or type(row["reader_requests"]) is not int or row["reader_requests"] < 0
                or set(row["predictions"]) != set(modes)):
            raise ValueError("unexpected sink trace or coverage")
        comparison = dict(prior[row["id"]][1]) if solo else {"meeting": ref["memo"]}
        for mode, width in modes.items():
            old = ref["predictions"][f"spokes{width}"]
            comparison[f"spokes{width}"] = old["counts"]
            c = row["predictions"][mode]
            validate_counts(c, row["pairs"], row["positive"], width, old["optimum"]["lower"], solo)
            comparison[mode] = {k: c[MAPPING.get(k, k)] for k in metrics(mode)}
        index[row["id"]] = row, comparison
    return index


def compare(records, ledger, solo=False):
    modes = SOLO_MODES if solo else MODES
    check_runs(ledger, 8 if solo else 7, modes, metrics)
    if ledger["revision"] != (SOLO_REVISION if solo else REVISION):
        raise ValueError("unexpected sink worker")
    index = validate(records, solo)
    totals = {m: Counter() for m in modes}
    for row in ledger["runs"]:
        meta, comparison = index[row["id"]]
        mode = row["policy"]
        if (any(row[k] != meta[k] for k in SHAPE)
                or any(row[k] != comparison[mode][k] for k in metrics(mode))):
            raise ValueError("worker and independent sink replay disagree")
        acc = totals[mode]
        for k in metrics(mode):
            acc[k] = max(acc[k], row[k]) if k.startswith("sink_max_") else acc[k]+row[k]
    return totals


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--solo", action="store_true")
    commands = parser.add_subparsers(required=True, dest="action")
    private = commands.add_parser("forecast")
    for name in ("source", "store", "reader", "original", "expanded"):
        private.add_argument(name, type=Path)
    record = commands.add_parser("capture")
    for name in ("source", "store", "binary", "private"):
        record.add_argument(name, type=Path)
    redact = commands.add_parser("project")
    for name in ("forecasts", "binary", "prefix"):
        redact.add_argument(name, type=Path)
    redact.add_argument("--revision", required=True)
    check = commands.add_parser("report")
    check.add_argument("--directory", type=Path)
    args = parser.parse_args()
    modes = SOLO_MODES if args.solo else MODES
    if args.action == "forecast":
        args.group, args.policy, args.prices = "both", "meeting", None
        for row in wdbench(args, None, evaluate=partial(replay, solo=args.solo)):
            print(json.dumps(row, sort_keys=True), flush=True)
    elif args.action == "capture":
        os.umask(0o077)
        os.environ["RAYON_NUM_THREADS"] = "2"
        capture(args, modes)
    elif args.action == "project":
        ledger = project(args.binary, args.prefix, args.revision, 8 if args.solo else 7, modes, metrics)
        compare(lines(args.forecasts), ledger, args.solo)
        runs = ledger.pop("runs")
        for row in [ledger, *runs]:
            print(json.dumps(row, sort_keys=True))
    else:
        directory = args.directory or RESULTS / ("solo" if args.solo else "sink")
        totals = compare(lines(directory / "predictions.jsonl"), read_ledger(directory / "runs.jsonl"), args.solo)
        print(json.dumps(totals, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
