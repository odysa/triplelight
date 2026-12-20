"""Project mixed sink probes onto independently predicted counters and typed answers."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path

from .capture import capture
from .dispatch import SHAPE, check_runs, project
from .relay_dispatch import read_ledger
from .report import RESULTS, lines
from .sink_dispatch import metrics as control_fields, validate as blind
from .sink_price_dispatch import PRICES, WIDTHS, report as check_prices

REVISION = "495c42b3d8a2cc7815b634fc997534a4c758be7a"
SUFFIXES = ("events", "items", "1", "4", "16")
BIDS = {f"bid{w}-{label}": (f"w{w}", i) for w in WIDTHS for i, label in enumerate(SUFFIXES)}
MODES = (*BIDS, "sink1", "sink4", "meeting")
FIELDS = ("alpha", "beta", "events", "edges", "rounds", "sink_max_roles", "sink_cycles",
          "items", "reused", "paid", "dual", "credit", "discount", "same_key", "free_rounds", "unread_credit")


def metrics(mode):
    return FIELDS if mode in BIDS else control_fields(mode)


def compare(ledger):
    check_runs(ledger, 9, MODES, metrics)
    if ledger["revision"] != REVISION:
        raise ValueError("incorrect worker revision")
    forecasts = lines(RESULTS / "sink" / "prices.jsonl")
    check_prices(forecasts)
    predictions = {r["id"]: r["predictions"] for r in forecasts}
    controls = blind(lines(RESULTS / "sink" / "predictions.jsonl"))
    totals = {mode: Counter() for mode in MODES}
    for row in ledger["runs"]:
        mode = row["policy"]
        shape, counts = controls[row["id"]]
        if mode in BIDS:
            w, i = BIDS[mode]
            c = predictions[row["id"]][w][i]
            if (row["alpha"], row["beta"]) != PRICES[i]:
                raise ValueError("wrong bid tariff")
            expected = c | dict(sink_max_roles=c["max_roles"], sink_cycles=c["cycles"],
                                reused=c["events"]-c["items"])
        else:
            expected = counts[mode]
        if (any(row[k] != expected[k] for k in metrics(mode))
                or any(row[k] != shape[k] for k in SHAPE)):
            raise ValueError("worker and independent mixed-price replay disagree")
        acc = totals[mode]
        for k in metrics(mode):
            if k.startswith("sink_max_") or k in ("alpha", "beta"):
                acc[k] = max(acc[k], row[k])
            else:
                acc[k] += row[k]
    return totals


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(required=True, dest="action")
    private = commands.add_parser("capture")
    for name in ("source", "store", "binary", "private"):
        private.add_argument(name, type=Path)
    redact = commands.add_parser("project")
    for name in ("binary", "prefix"):
        redact.add_argument(name, type=Path)
    redact.add_argument("--revision", required=True)
    check = commands.add_parser("report")
    check.add_argument("--ledger", type=Path, default=RESULTS / "sink" / "bids.jsonl")
    args = parser.parse_args()
    if args.action == "capture":
        os.umask(0o077)
        os.environ["RAYON_NUM_THREADS"] = "2"
        capture(args, MODES)
    elif args.action == "project":
        ledger = project(args.binary, args.prefix, args.revision, 9, MODES, metrics)
        compare(ledger)
        runs = ledger.pop("runs")
        for row in [ledger, *runs]:
            print(json.dumps(row, sort_keys=True))
    else:
        print(json.dumps(compare(read_ledger(args.ledger)), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
