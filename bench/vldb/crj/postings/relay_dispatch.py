"""Reconstruct all relay and assist counters on the frozen private endpoint order."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path

from ..oracle.graph import pairs
from .capture import capture
from .check import Transcript
from .dispatch import CORE, SHAPE, check_runs, project
from .model import run as control
from .relay import CITED, INTERVALS, PACE, RESIDUAL, WINDOW, run
from .report import RESULTS, lines, wd_cases
from .wdbench import wdbench

WORKERS = {
    "relay": ("b09ac5f90380ad13d1e87045fc55317ba410835f", RESIDUAL),
    "assist": ("09dbc461019ae9c449faf77016c9333c4e4a5d80", tuple(INTERVALS)),
    "frontier": ("deac314db805069e7c4cc3351cc6824a72f8e923", tuple(WINDOW)),
    "cited": ("24bb50bc5e3125eb87695814fb533561289bf473", tuple(CITED)),
}
BUILDS = WORKERS | {"skip": ("2383586f45a203f0deed208f7dd47d0ed7b1cb4c", tuple(CITED))}


def metrics(mode):
    fields = CORE + ("relayed",)
    if mode not in INTERVALS:
        fields += ("sealed",)
    if mode in PACE:
        fields += ("exposures", "assisted")
    if mode in CITED:
        fields += ("citation_miss", "citation_no", "citation_yes")
    return fields


def modes(model):
    return [mode for _, arms in WORKERS.values() for mode in arms
            if mode.endswith("-paired") == (model == "paired")]


def prediction_fields(mode):
    expected = metrics(mode) + ("sources", "targets")
    return expected + ("unopened_misses",) if mode in CITED else expected


def replay(graph, obj, **_):
    audit = Transcript(obj, graph)
    rows = pairs(obj["pairs"])
    if len(rows) != len(set(rows)) or audit.advance:
        raise ValueError("expected a frozen first-distinct control trace")
    memo = control(graph, rows, obj["plus"], obj["inverse"], meeting=audit.meeting, advance=False, audit=audit)
    predictions = {}
    for mode in modes(obj["strategy"]):
        counts, answers = run(graph, rows, obj["plus"], obj["inverse"], mode)
        if answers != memo.answers:
            raise ArithmeticError("relay policy changed an endpoint answer")
        predictions[mode] = vars(counts)
    return dict(pairs=len(rows), model=obj["strategy"], positive=sum(memo.answers.values()),
                memo=memo.stats(), predictions=predictions)


def sanitize(row):
    fields = (*SHAPE, "id", "model", "positive", "prefix_opt", "trace_sha256", "demand_sha256")
    predictions = {m: {k: p[k] for k in prediction_fields(m)} for m, p in row["predictions"].items()}
    return {k: row[k] for k in fields} | {"predictions": predictions}


def forecast(args):
    args.group = args.policy = "both"
    args.prices = None
    for row in wdbench(args, None, evaluate=replay):
        print(json.dumps(sanitize(row), sort_keys=True), flush=True)


def validate_predictions(forecasts):
    """Bind the forecasts to the frozen trace commitments and ordinary optima."""
    public = {(r["id"], r["model"]): r for r in lines(RESULTS / "wdbench.jsonl")}
    index = {}
    expected = list(wd_cases())
    if len(forecasts) != len(expected):
        raise ValueError("incomplete relay forecasts")
    for row, case in zip(forecasts, expected, strict=True):
        if (set(row) != {*case, "positive", "predictions"}
                or any(row[k] != v or type(row[k]) is not type(v) for k, v in case.items())
                or set(row["predictions"]) != set(modes(row["model"]))
                or type(row["positive"]) is not int
                or row["positive"] != public[row["id"], row["model"]]["positive"]):
            raise ValueError("unexpected relay case or trace identity")
        for mode, counts in row["predictions"].items():
            if (set(counts) != set(prediction_fields(mode))
                    or any(type(n) is not int or n < 0 for n in counts.values())):
                raise ValueError("invalid relay counters")
            rounds = counts["rounds"]
            assisted = counts.get("assisted", 0)
            exposure = counts.get("exposures", 0)
            for field in ("sources", "targets"):
                extra = counts[field] - row[field]
                if not 0 <= extra <= min(row[field], exposure):
                    raise ValueError("unexplained auxiliary root count")
            if (rounds > row["prefix_opt"] or counts["events"] != 2*rounds + assisted
                    or counts["edges"] > counts["events"] or counts["relayed"] > row["positive"]
                    or counts.get("sealed", 0) > row["pairs"] - row["positive"]
                    or counts.get("citation_yes", 0) > counts["relayed"]
                    or counts.get("unopened_misses", 0) > counts.get("citation_miss", 0)
                    or not PACE.get(mode, 1)*assisted <= exposure <= 2*max(0, rounds-1)):
                raise ValueError("invalid relay arithmetic")
            index[row["id"], mode] = row
    return index


def compare(label, ledger, forecasts):
    revision, policies = BUILDS[label]
    check_runs(ledger, 4, policies, metrics)
    if ledger["revision"] != revision:
        raise ValueError("unexpected worker revision")
    index = validate_predictions(forecasts)
    totals = {mode: Counter() for mode in policies}
    for attempt in ledger["runs"]:
        mode = attempt["policy"]
        expected = index[attempt["id"], mode]
        fields = expected["predictions"][mode]
        if label == "skip":
            fields = fields | {"citation_miss": fields["citation_miss"] - fields["unopened_misses"]}
        if (any(attempt[k] != expected[k] for k in ("rows", "pairs"))
                or any(attempt[k] != fields[k] for k in (*metrics(mode), "sources", "targets"))):
            raise ValueError("worker disagrees with independent relay replay")
        totals[mode].update(fields)
    return totals


def read_ledger(path):
    meta, *rows = lines(path)
    if "runs" in meta:
        raise ValueError("unexpected embedded runs")
    return {**meta, "runs": rows}


def report(directory):
    predictions = lines(directory / "predictions.jsonl")
    totals = {}
    for label in BUILDS:
        ledger = read_ledger(directory / f"{label}.jsonl")
        for policy, counters in compare(label, ledger, predictions).items():
            totals[f"skip-{policy}" if label == "skip" else policy] = counters
    return totals


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(required=True, dest="action")
    private = commands.add_parser("forecast")
    for name in ("source", "store", "reader", "original", "expanded"):
        private.add_argument(name, type=Path)
    record = commands.add_parser("capture")
    record.add_argument("label", choices=BUILDS)
    for name in ("source", "store", "binary", "private"):
        record.add_argument(name, type=Path)
    redact = commands.add_parser("project")
    redact.add_argument("label", choices=BUILDS)
    for name in ("forecasts", "binary", "prefix"):
        redact.add_argument(name, type=Path)
    redact.add_argument("--revision", required=True)
    check = commands.add_parser("report")
    check.add_argument("--directory", type=Path, default=RESULTS / "relay")
    args = parser.parse_args()
    if args.action == "forecast":
        forecast(args)
    elif args.action == "capture":
        os.umask(0o077)
        os.environ["RAYON_NUM_THREADS"] = "2"
        capture(args, BUILDS[args.label][1])
    elif args.action == "project":
        ledger = project(args.binary, args.prefix, args.revision, 4, BUILDS[args.label][1], metrics)
        compare(args.label, ledger, lines(args.forecasts))
        runs = ledger.pop("runs")
        for row in [ledger, *runs]:
            print(json.dumps(row, sort_keys=True))
    else:
        print(json.dumps(report(args.directory), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
