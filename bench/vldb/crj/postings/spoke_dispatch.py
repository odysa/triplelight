"""Reconstruct the chronological prefix cut privately or verify the public ledger."""
import argparse
from collections import Counter
from fractions import Fraction
import json
import os
from pathlib import Path

from ..oracle.graph import pairs
from ..prefixes.flow import Checked
from ..prefixes.measure import WIDE
from .capture import capture
from .check import Transcript
from .dispatch import CORE, SHAPE, check_runs, project
from .model import run as control
from .relay_dispatch import read_ledger
from .report import RESULTS, lines, wd_cases
from .spoke_cut import SpokeCut
from .spokes import run
from .wdbench import wdbench

REVISION = "e3fcee753313bb380856af72d18b6cd5131fd384"
WIDTHS = {"spokes1": 1, "spokes4": 4}
MODES = ("meeting", *WIDTHS)


def metrics(mode):
    if mode == "meeting":
        return CORE
    return CORE + ("citation_yes", "citation_no", "citation_miss", "sealed", "relayed", "rect_yes", "rect_no")


def replay(graph, obj, solver, **_):
    audit = Transcript(obj, graph)
    rows = pairs(obj["pairs"])
    if not audit.meeting or audit.advance or len(rows) != len(set(rows)):
        raise ValueError("expected the original first-distinct meeting order")
    memo = control(graph, rows, obj["plus"], obj["inverse"], meeting=True, advance=False, audit=audit)
    free = {(s, t) for s, t, _ in obj["zero"]}
    predictions = {}
    for mode, width in WIDTHS.items():
        c, answers, paid = run(graph, rows, obj["plus"], obj["inverse"], width)
        if answers != memo.answers or c.events != sum(paid.values()):
            raise ArithmeticError("spoke answers or charges disagree")
        cut = SpokeCut(graph, answers, obj["inverse"], width, free, paid, WIDE, solver)
        predictions[mode] = dict(counts=vars(c), optimum=cut.solve())
        del cut
    return dict(pairs=len(rows), memo=memo.stats(), positive=sum(memo.answers.values()),
                predictions=predictions)


def forecast(args):
    args.policy = "meeting"
    args.group = "both"
    args.prices = None
    for row in wdbench(args, Checked(args.flow.resolve(strict=True)), evaluate=replay):
        print(json.dumps(row, sort_keys=True), flush=True)


def _check_cut(record, ceiling):
    counters = record["counts"]
    cut = record["optimum"]
    lo, hi = counters["rounds"], counters["events"]
    numeric = {"work", "lower", "upper", "passes", "intersection_checks", "extra_events"}
    if (set(record) != {"counts", "optimum"} or not cut["history"] or cut["work"] != hi
            or set(cut) != numeric | {"exact", "ratio", "history", "initial", "stopped"}
            or any(type(cut[k]) is not int for k in numeric)
            or cut["exact"] is not True or cut["stopped"] != "exact"
            or cut["passes"] != len(cut["history"]) or cut["passes"] > WIDE.passes):
        raise ValueError("missing exact cut")
    extra = checks = 0
    for i, step in enumerate(cut["history"]):
        if (set(step) != {"extra_events", "intersection_checks", "lower", "upper"}
                or any(type(v) is not int for v in step.values())
                or not lo <= step["lower"] <= step["upper"] <= hi
                or not checks <= step["intersection_checks"] <= WIDE.intersections
                or not extra <= step["extra_events"] <= min(WIDE.extra_events, extra+lo)):
            raise ValueError("invalid spoke-bound refinement")
        lo, hi = step["lower"], step["upper"]
        extra, checks = step["extra_events"], step["intersection_checks"]
        if not i and (extra or [lo, hi] != cut["initial"]):
            raise ValueError("unexpected first pass")
    ratio = str(Fraction(counters["events"], lo)) if lo else None
    if (lo != hi or lo > ceiling or lo != cut["lower"] or hi != cut["upper"]
            or extra != cut["extra_events"] or checks != cut["intersection_checks"]
            or cut["ratio"] != ratio):
        raise ValueError("spoke optimum or ratio mismatch")
    return lo


def validate(records):
    originals = {r["id"]: r for r in lines(RESULTS / "wdbench.jsonl") if r["model"] == "meeting"}
    expected = [{k: v for k, v in r.items() if k != "model"} for r in wd_cases() if r["model"] == "meeting"]
    index = {}
    for row, case in zip(records, expected, strict=True):
        old = originals[case["id"]]
        if (set(row) != {*case, "reader_requests", "positive", "memo", "predictions"}
                or any(row[k] != v or type(row[k]) is not type(v) for k, v in case.items())
                or type(row["positive"]) is not int or row["positive"] != old["positive"]
                or type(row["reader_requests"]) is not int or row["reader_requests"] < 0
                or row["memo"] != {k: v for k, v in old["memo"].items() if k != "ratio"}
                or set(row["predictions"]) != set(WIDTHS)):
            raise ValueError("wrong meeting trace or coverage")
        index[row["id"]] = row
        upper = row["prefix_opt"]
        for policy, width in WIDTHS.items():
            record = row["predictions"][policy]
            c = record["counts"]
            if (set(c) != set(metrics(policy))
                    or any(type(n) is not int or n < 0 for n in c.values())
                    or not c["edges"] <= c["events"] == 2*c["rounds"] <= WIDE.events
                    or not c["rect_no"] <= c["sealed"] <= row["pairs"]-row["positive"]
                    or not c["rect_yes"] <= c["relayed"] == c["citation_yes"] <= row["positive"]
                    or c["citation_miss"]+c["citation_no"]+c["citation_yes"] > row["pairs"]*width*(width+2)):
                raise ValueError("invalid chronological counters")
            upper = _check_cut(record, upper)
    return index


def compare(records, ledger):
    check_runs(ledger, 5, MODES, metrics)
    if ledger["revision"] != REVISION:
        raise ValueError("expected the frozen spoke worker")
    index = validate(records)
    totals = {m: Counter() for m in MODES}
    for row in ledger["runs"]:
        mode, predicted = row["policy"], index[row["id"]]
        if mode == "meeting":
            c, price = predicted["memo"], predicted["prefix_opt"]
        else:
            p = predicted["predictions"][mode]
            c, price = p["counts"], p["optimum"]["lower"]
        if any(row[k] != predicted[k] for k in SHAPE) or any(row[k] != c[k] for k in metrics(mode)):
            raise ValueError("worker and independent spoke replay disagree")
        totals[mode].update({k: row[k] for k in metrics(mode)})
        totals[mode]["optimum"] += price
    return totals


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(required=True, dest="action")
    private = commands.add_parser("forecast")
    for name in ("source", "store", "reader", "original", "expanded", "flow"):
        private.add_argument(name, type=Path)
    record = commands.add_parser("capture")
    for name in ("source", "store", "binary", "private"):
        record.add_argument(name, type=Path)
    redact = commands.add_parser("project")
    for name in ("forecasts", "binary", "prefix"):
        redact.add_argument(name, type=Path)
    redact.add_argument("--revision", required=True)
    check = commands.add_parser("report")
    check.add_argument("--directory", type=Path, default=RESULTS / "spokes")
    args = parser.parse_args()
    if args.action == "forecast":
        forecast(args)
    elif args.action == "capture":
        os.umask(0o077)
        os.environ["RAYON_NUM_THREADS"] = "2"
        capture(args, MODES)
    elif args.action == "project":
        ledger = project(args.binary, args.prefix, args.revision, 5, MODES, metrics)
        compare(lines(args.forecasts), ledger)
        runs = ledger.pop("runs")
        for row in [ledger, *runs]:
            print(json.dumps(row, sort_keys=True))
    else:
        totals = compare(lines(args.directory / "predictions.jsonl"), read_ledger(args.directory / "runs.jsonl"))
        print(json.dumps(totals, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
