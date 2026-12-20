"""Forecast first-pop sign schedules privately and check a redacted worker ledger."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path

from ..oracle.graph import pairs
from .capture import capture
from .check import Transcript
from .cycles import FIELDS, RULES, simulate
from .dispatch import SHAPE, check_runs, project
from .ground_dispatch import report as grounded
from .model import run as control
from .relay_dispatch import read_ledger
from .report import RESULTS, lines
from .sink import Counters
from .sink_bid_dispatch import FIELDS as FUNDING, compare as check_bids, metrics as previous
from .sink_dispatch import MAPPING, metrics as basic, validate as blind
from .sink_price_dispatch import FIELDS as PRICES, verify as bill
from .wdbench import wdbench

REVISION = "58e8aa9a49cecc5c8e2157014d5375e004054af2"
CYCLES = {f"cycle-{rule}{w}": (rule, w) for w in (1, 4) for rule in RULES}
MODES = (*CYCLES, "bid1-4", "bid4-4", "sink1", "sink4", "meeting")


def metrics(mode):
    if mode not in CYCLES:
        return previous(mode)
    rule, width = CYCLES[mode]
    keys = basic(f"sink{width}") + FIELDS
    return tuple(dict.fromkeys(keys + (FUNDING if rule == "priced" else ())))


def replay(graph, obj, **_):
    audit = Transcript(obj, graph)
    rows = pairs(obj["pairs"])
    if not audit.meeting or audit.advance or len(rows) != len(set(rows)):
        raise ValueError("expected first-distinct meeting requests")
    memo = control(graph, rows, obj["plus"], obj["inverse"], meeting=True, advance=False, audit=audit)
    predictions = {}
    for mode, (rule, width) in CYCLES.items():
        counts, observed = simulate(graph, rows, obj["plus"], obj["inverse"], width, rule)
        if observed != memo.answers:
            raise ArithmeticError("component inference changed a verdict")
        predictions[mode] = counts
    return dict(pairs=len(rows), memo=memo.stats(), positive=sum(memo.answers.values()), predictions=predictions)


def _counts(c, row, rule, width, optimum):
    fields = {*vars(Counters()), *FIELDS}
    if rule == "priced":
        fields.update((*PRICES, "alpha", "beta"))
    if set(c) != fields or any(type(v) is not int or v < 0 for v in c.values()):
        raise ValueError("invalid cycle counters")
    n, pos = row["pairs"], row["positive"]
    solved = c["transfer_no"] + c["transfer_yes"]
    if (solved != c["unions"] or solved > n or not c["descent_groups"] <= c["descent_no"]
            or c["descent_no"]+c["transfer_no"]+c["sealed"] > n-pos
            or c["transfer_yes"]+c["relayed"] > pos
            or c["rect_yes"] > c["relayed"] or c["rect_no"] > c["sealed"]
            or c["relayed"] != c["citation_yes"]
            or not c["citation_yes"]+c["citation_no"]+c["citation_miss"] == c["probes"]
            <= c["visits"]*width*(width+2) or c["live"] > c["citation_miss"]
            or (rule == "descent" and solved) or (rule == "transfer" and c["descent_no"])):
        raise ValueError("invalid sign closure")
    full, r, e, roles = c["full_rounds"], c["rounds"], c["events"], c["sink_roles"]
    if (not c["max_streak"] <= c["anchors"] == r-full <= c["cycle_rounds"] <= r
            or (rule == "anchor" and c["anchors"] != c["cycle_rounds"])
            or (rule == "reserve" and c["max_streak"] > 3)
            or (rule not in ("anchor", "reserve") and c["anchors"])
            or not r <= e <= roles <= min(2*c["scc_members"], c["max_roots"]*r)
            or c["max_depth"] > n or c["max_scc"] > n or c["edges"] > e
            or c["max_roots"] > 2*c["max_scc"] or not 1 <= c["max_depth"] <= c["visits"]):
        raise ValueError("invalid cycle progress")
    if rule == "priced":
        bill({k: c[k] for k in (*PRICES, "alpha", "beta")}, 4, 1, row["sources"]+row["targets"])
        if (c["max_roles"] != c["max_roots"] or c["cycles"] != c["cycle_rounds"]
                or c["dual"] > 5*optimum):
            raise ValueError("invalid mixed price bound")
    elif (full > optimum or e != roles or e < 2*r
          or rule != "anchor" and e > c["max_roots"]*full):
        raise ValueError("invalid chronological full-round bound")


def compare(records, ledger):
    check_runs(ledger, 10, MODES, metrics)
    if ledger["revision"] != REVISION:
        raise ValueError("unexpected cycle worker")
    directory = RESULTS / "sink"
    baseline = blind(lines(directory / "predictions.jsonl"))
    bids = read_ledger(directory / "bids.jsonl")
    check_bids(bids)
    old = {(r["id"], r["policy"]): r for r in bids["runs"]}
    order = grounded(lines(directory / "ground.jsonl"))
    new = {}
    for i, (r, (ref, _)) in enumerate(zip(records, baseline.values(), strict=True)):
        if (set(r) != set(ref)
                or any(r[k] != v or type(r[k]) is not type(v) for k, v in ref.items()
                       if k not in ("reader_requests", "predictions"))
                or type(r["reader_requests"]) is not int or r["reader_requests"] < 0
                or set(r["predictions"]) != set(CYCLES)):
            raise ValueError("unexpected sign trace or coverage")
        for mode, (rule, w) in CYCLES.items():
            c = r["predictions"][mode]
            bound = order[f"w{w}"][i]
            if bound["lower"] != bound["upper"]:
                raise ValueError("expected an exact chronological optimum")
            _counts(c, r, rule, w, bound["lower"])
            new[r["id"], mode] = c | {k: c[v] for k, v in MAPPING.items() if k != "sink_roles"}
            if rule == "priced":
                new[r["id"], mode]["reused"] = c["events"]-c["items"]
    totals = {m: Counter() for m in MODES}
    for row in ledger["runs"]:
        key = row["id"], row["policy"]
        mode = row["policy"]
        shape = baseline[row["id"]][0]
        predicted = (new if mode in CYCLES else old)[key]
        if (any(row[k] != predicted[k] for k in metrics(mode))
                or any(row[k] != shape[k] for k in SHAPE)):
            raise ValueError("worker and independent component replay disagree")
        acc = totals[mode]
        for k in metrics(mode):
            if k.startswith("sink_max_") or k in ("alpha", "beta", "max_streak"):
                acc[k] = max(acc[k], row[k])
            else:
                acc[k] += row[k]
    return totals


def main():
    parser = argparse.ArgumentParser(description=__doc__)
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
    check.add_argument("--directory", type=Path, default=RESULTS / "signs")
    args = parser.parse_args()
    if args.action == "forecast":
        args.group, args.policy, args.prices = "both", "meeting", None
        for row in wdbench(args, None, evaluate=replay):
            print(json.dumps(row, sort_keys=True), flush=True)
    elif args.action == "capture":
        os.umask(0o077)
        os.environ["RAYON_NUM_THREADS"] = "2"
        capture(args, MODES)
    elif args.action == "project":
        ledger = project(args.binary, args.prefix, args.revision, 10, MODES, metrics)
        compare(lines(args.forecasts), ledger)
        runs = ledger.pop("runs")
        for row in [ledger, *runs]:
            print(json.dumps(row, sort_keys=True))
    else:
        totals = compare(lines(args.directory / "predictions.jsonl"), read_ledger(args.directory / "runs.jsonl"))
        print(json.dumps(totals, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
