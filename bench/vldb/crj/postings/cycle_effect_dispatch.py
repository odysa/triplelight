"""Reconstruct the width-four exclusion effect on the expanded frozen batch."""
import argparse
import json
from pathlib import Path

from ..oracle.graph import Graph, offline, pairs
from ..prefixes.capture import LARGE
from .check import Transcript
from .cycle_effect import COUNTERS, VARIANTS, experiment
from .model import run as control
from .report import RESULTS, lines
from .wdbench import wdbench

MEASURED = {
    "unit": dict(plain="sink4", transfer="cycle-transfer4", descent="cycle-descent4", both="cycle-both4"),
    "priced": dict(plain="bid4-4", both="cycle-priced4"),
}


def small():
    graph = Graph(range(7), [(0, 1), (1, 0), (5, 2), (6, 2), (5, 3), (3, 4)])
    rows = [(0, 2), (1, 2), (0, 3), (1, 4), (3, 2)]
    answers = offline(graph, rows, True, False).decisions
    return {k: experiment(graph, rows, True, False, 4, k == "priced", answers) for k in MEASURED}


def replay(graph, obj, **_):
    audit = Transcript(obj, graph)
    rows = pairs(obj["pairs"])
    if not audit.meeting or audit.advance or len(rows) != len(set(rows)):
        raise ValueError("expected first-distinct meeting requests")
    plus, inverse = obj["plus"], obj["inverse"]
    memo = control(graph, rows, plus, inverse, meeting=True, advance=False, audit=audit)
    effects = {k: experiment(graph, rows, plus, inverse, 4, k == "priced", memo.answers) for k in MEASURED}
    return dict(pairs=len(rows), memo=memo.stats(), positive=sum(memo.answers.values()), effects=effects)


def _counts(row, fields):
    if set(row) != set(fields) or any(type(v) is not int or v < 0 for v in row.values()):
        raise ValueError("invalid effect counts")


def _difference(before, after, delta):
    if set(delta) != {"added", "lost"}:
        raise ValueError("unknown change direction")
    net = dict.fromkeys((*COUNTERS, "cells"), 0)
    for polarity, direction in ((1, "added"), (-1, "lost")):
        sides = delta[direction]
        if set(sides) != {"f", "r"}:
            raise ValueError("missing orientation")
        for c in sides.values():
            _counts(c, (*net, "roles"))
            if (c["events"] != c["ends"]+c["fresh"]+c["repeat"]
                    or max(c["roles"], c["cells"]) > c["events"]):
                raise ValueError("inconsistent prefix suffix")
            for k in net:
                net[k] += polarity*c[k]
    if (net["events"] != after["events"]-before["events"]
            or net["fresh"]+net["repeat"] != after["edges"]-before["edges"]
            or net["cells"] != after["distinct"]-before["distinct"]):
        raise ValueError("terminal prefix changes disagree with trajectory")
    return net


def check(effects, measured):
    summary = {}
    if set(effects) != set(MEASURED):
        raise ValueError("missing price treatment")
    for tariff, item in effects.items():
        totals = item["totals"]
        if (set(item) != {"totals", "overall", "transfer", "with_transfer", "without_transfer"}
                or set(totals) != set(VARIANTS)):
            raise ValueError("missing intervention")
        for variant, c in totals.items():
            fields = {"events", "edges", "rounds", "distinct", "transfer_no", "descent_no", "descent_groups"}
            if tariff == "priced":
                fields.update(("items", "paid"))
            _counts(c, fields)
            if tariff == "priced" and (c["paid"] != 4*c["items"]+c["events"] or c["items"] != c["distinct"]):
                raise ValueError("incorrect posting bill")
            mode = MEASURED[tariff].get(variant)
            if measured is not None and mode:
                prior = measured[mode]
                if any(c[k] != prior.get(k, 0) for k in fields if k != "distinct"):
                    raise ValueError("trajectory differs from measured worker")
        summary[tariff] = _difference(totals["plain"], totals["both"], item["overall"])
        _difference(totals["plain"], totals["transfer"], item["transfer"])
        if item["with_transfer"]["delta"] != item["without_transfer"]["delta"]:
            raise ValueError("different attribution with and without transfer")
        for treatment, start, end in (("with_transfer", "transfer", "both"),
                                      ("without_transfer", "plain", "descent")):
            trial = dict(item[treatment])
            _difference(totals[start], totals[end], trial.pop("delta"))
            _counts(trial, ("common_rounds", "common_events", "members", "sources", "targets",
                            "bypassed_rounds", "bypassed_events", "catch_up_events"))
            if (not 0 < trial["bypassed_events"] <= trial["catch_up_events"]
                    or trial["common_events"]+trial["catch_up_events"] > totals[end]["events"]
                    or trial["common_rounds"]+trial["bypassed_rounds"] > totals[start]["rounds"]):
                raise ValueError("impossible exclusion position")
    return summary


def report(row):
    folder = RESULTS / "signs"
    ref, = (r for r in lines(folder / "predictions.jsonl") if r["id"] == LARGE)
    if (set(row) != (set(ref)-{"predictions"}) | {"effects"}
            or any(row[k] != v for k, v in ref.items() if k not in ("reader_requests", "predictions"))
            or type(row["reader_requests"]) is not int or row["reader_requests"] < 0):
        raise ValueError("unexpected intervention input")
    measured = {r["policy"]: r for r in lines(folder / "runs.jsonl")[1:] if r["id"] == LARGE}
    return check(row["effects"], measured)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(required=True, dest="action")
    private = commands.add_parser("forecast")
    for name in ("source", "store", "reader", "original", "expanded"):
        private.add_argument(name, type=Path)
    commands.add_parser("small")
    commands.add_parser("report")
    args = parser.parse_args()
    if args.action == "forecast":
        args.group, args.policy, args.prices = "expanded", "meeting", None
        row, = wdbench(args, None, evaluate=replay)
        report(row)
        print(json.dumps(row, sort_keys=True, indent=2))
    elif args.action == "report":
        row = json.loads((RESULTS / "signs" / "effect.json").read_bytes())
        print(json.dumps(report(row), sort_keys=True, indent=2))
    else:
        print(json.dumps(small(), sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
