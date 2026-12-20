"""Audit bounded arbitrary-order cuts on the original private meeting transcripts."""
import argparse
from heapq import heappop, heappush
from itertools import groupby
import json
from pathlib import Path

from ..oracle.graph import pairs
from ..prefixes.flow import Checked
from ..prefixes.measure import WIDE
from .check import Transcript
from .ground import GroundCut
from .model import run as control
from .report import RESULTS, lines
from .sink_dispatch import validate as blind
from .spoke_dispatch import validate as fixed
from .wdbench import wdbench

BRANCHES = 4
WIDTHS = (1, 4)


def replay(graph, obj, solver, witness=None, **_):
    audit = Transcript(obj, graph)
    rows = pairs(obj["pairs"])
    if not audit.meeting or audit.advance or len(rows) != len(set(rows)):
        raise ValueError("expected the original first-distinct meeting batch")
    free = {(s, t) for s, t, _ in obj["zero"]}
    memo = control(graph, rows, obj["plus"], obj["inverse"], meeting=True, advance=False, audit=audit)
    predictions = {}
    for width in WIDTHS:
        candidate = None

        def recover(plan, order):
            nonlocal candidate
            if candidate is None or plan.cost < candidate[0].cost:
                candidate = (plan, order)

        cut = GroundCut(graph, memo.answers, obj["inverse"], width, free, memo.lengths, WIDE, solver)
        bound = cut.solve(max_branches=BRANCHES, recover=recover if witness is not None else None)
        del cut
        if witness is not None:
            if candidate is None or not bound["exact"] or candidate[0].cost != bound["lower"]:
                raise ArithmeticError("no optimal grounded witness")
            witness(width, rows, memo.answers, *candidate)
        predictions[f"w{width}"] = bound
    return dict(pairs=len(rows), memo=memo.stats(), positive=sum(memo.answers.values()),
                predictions=predictions)


def _natural(n):
    return type(n) is int and n >= 0


def verify(entry, work, size):
    """Reconstruct best-first numerical bounds without exposing the private premises."""
    fields = ("work", "lower", "upper", "branches", "extra_events", "probes")
    history = entry["history"]
    if (set(entry) != {*fields, "exact", "history", "stopped"} or not all(_natural(entry[k]) for k in fields)
            or entry["work"] != work or not 0 < len(history) <= WIDE.passes):
        raise ValueError("invalid arbitrary-order receipt")
    pending, upper = [0], work
    branches = probes = spent = 0
    for branch, group in groupby(enumerate(history), key=lambda item: item[1]["branch"]):
        branches += 1
        if not pending or pending[0] >= upper or branch != branches or branches > BRANCHES:
            raise ValueError("bad search order")
        cost, active = heappop(pending), True
        for index, step in group:
            numeric = {"cost", "branch", "extra_events", "probes"}
            block = step["conflict"]
            if (set(step) != numeric | {"conflict"} or not all(_natural(step[k]) for k in numeric)
                    or not active or step["cost"] < cost or not probes <= step["probes"] <= WIDE.intersections
                    or step["extra_events"] != spent
                    or (block is not None and (not _natural(block) or block == 1 or block > size))):
                raise ValueError("invalid branch or refinement counters")
            cost, probes = step["cost"], step["probes"]
            if cost >= upper:
                active = False
            elif block == 0:
                active, upper = False, cost
            elif block is not None:
                if len(pending)+block > 4096:
                    raise ValueError("unbounded search queue")
                for _ in range(block):
                    heappush(pending, cost)
                active = False
            else:
                if index+1 >= len(history):
                    raise ValueError("unfinished refinement")
                extra = history[index+1]["extra_events"]
                if not _natural(extra) or not spent < extra <= min(WIDE.extra_events, spent+cost):
                    raise ValueError("invalid extra inspections")
                spent = extra
        if active:
            raise ValueError("branch ended before refinement")
    lower = min(upper, pending[0]) if pending else upper
    if (entry["branches"] != branches or entry["probes"] != probes or entry["extra_events"] != spent
            or entry["lower"] != lower or entry["upper"] != upper or entry["exact"] is not (lower == upper)
            or entry["stopped"] != ("exact" if lower == upper else "branches")
            or (lower < upper and branches != BRANCHES)):
        raise ValueError("branch-and-bound disagreement")
    return lower, upper


def report(records):
    original = fixed(lines(RESULTS / "spokes" / "predictions.jsonl"))
    observed = blind(lines(RESULTS / "sink" / "predictions.jsonl"))
    result = {f"w{w}": [] for w in WIDTHS}
    for row, ref in zip(records, original.values(), strict=True):
        if (set(row) != set(ref)
                or any(row[k] != v or type(row[k]) is not type(v) for k, v in ref.items()
                       if k not in ("reader_requests", "predictions"))
                or not _natural(row["reader_requests"]) or set(row["predictions"]) != set(result)):
            raise ValueError("wrong trace, answers or policies")
        ident = row["id"]
        windows = {}
        for w in WIDTHS:
            entry = row["predictions"][f"w{w}"]
            lower, upper = verify(entry, row["memo"]["events"], row["pairs"])
            c = observed[ident][1][f"sink{w}"]
            prior = ref["predictions"][f"spokes{w}"]["optimum"]["lower"]
            lower, upper = max(lower, c["rounds"]), min(upper, c["events"], prior)
            if lower > upper:
                raise ValueError("order bound contradicts independent prior receipts")
            windows[w] = lower, upper
            result[f"w{w}"].append(dict(id=ident, lower=lower, upper=upper, rounds=c["rounds"],
                                         events=c["events"], fixed=prior))
        if windows[4][0] > windows[1][1]:
            raise ValueError("wider windows lost a prefix proof")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(required=True, dest="action")
    private = commands.add_parser("forecast")
    for name in ("source", "store", "reader", "original", "expanded", "flow"):
        private.add_argument(name, type=Path)
    check = commands.add_parser("report")
    check.add_argument("--receipts", type=Path, default=RESULTS / "sink" / "ground.jsonl")
    args = parser.parse_args()
    if args.action == "forecast":
        args.group, args.policy, args.prices = "both", "meeting", None
        for row in wdbench(args, Checked(args.flow.resolve(strict=True)), evaluate=replay):
            print(json.dumps(row, sort_keys=True), flush=True)
    else:
        print(json.dumps(report(lines(args.receipts)), sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
