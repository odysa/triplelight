"""Untimed mixed-price chronological models over frozen first-distinct inputs."""
import argparse
from collections import Counter
import json
from pathlib import Path

from ..oracle.graph import pairs
from .check import Transcript
from .ground_dispatch import report as grounded
from .model import run as control
from .report import RESULTS, lines
from .sink_dispatch import validate as blind
from .sink_price import priced
from .sink_price_checks import joint_lower
from .wdbench import wdbench

PRICES = ((0, 1), (1, 0), (1, 1), (4, 1), (16, 1))
WIDTHS = (1, 4)
FIELDS = ("events", "edges", "rounds", "max_roles", "cycles", "items", "paid", "dual", "credit",
          "discount", "same_key", "free_rounds", "unused_private", "unread_credit", "pending")


def replay(graph, obj, **_):
    audit = Transcript(obj, graph)
    rows = pairs(obj["pairs"])
    if not audit.meeting or audit.advance or len(rows) != len(set(rows)):
        raise ValueError("need first-distinct meeting requests")
    memo = control(graph, rows, obj["plus"], obj["inverse"], meeting=True, advance=False, audit=audit)
    predictions = {}
    for width in WIDTHS:
        curve = predictions[f"w{width}"] = []
        for a, b in PRICES:
            c, observed = priced(graph, rows, obj["plus"], obj["inverse"], width, a, b)
            if observed != memo.answers:
                raise ArithmeticError("mixed financing changed the verdicts")
            curve.append(c)
    return dict(pairs=len(rows), memo=memo.stats(), positive=sum(memo.answers.values()),
                predictions=predictions)


def verify(c, a, b, supply):
    if (set(c) != {*FIELDS, "alpha", "beta"} or (a, b) != (c["alpha"], c["beta"])
            or any(type(v) is not int or v < 0 for v in c.values())):
        raise ValueError("invalid price row")
    charged = c["rounds"]-c["free_rounds"]
    if (not 0 <= c["cycles"] <= c["rounds"] <= c["events"] <= c["rounds"]*c["max_roles"]
            or not c["same_key"] <= c["cycles"]
            or not 0 <= charged <= c["dual"] <= charged*(a+b)
            or (b and c["free_rounds"]) or c["pending"] > supply or c["max_roles"] > supply
            or max(c["edges"], c["items"]) > c["events"]
            or c["paid"] != c["items"]*a+c["events"]*b or c["unused_private"]
            or not c["dual"] <= c["paid"] <= c["credit"] == c["paid"]+c["unread_credit"]
            or c["credit"]+c["discount"] > c["max_roles"]*c["dual"]
            or c["unread_credit"] > (a+b-1)*c["pending"]):
        raise ValueError("invalid mixed-price counters")


def report(records):
    expected = lines(RESULTS / "sink" / "predictions.jsonl")
    baseline = blind(expected)
    orders = grounded(lines(RESULTS / "sink" / "ground.jsonl"))
    result = {name: [Counter() for _ in PRICES] for name in orders}
    for i, (row, old) in enumerate(zip(records, expected, strict=True)):
        if (set(row) != set(old)
                or any(row[k] != v or type(row[k]) is not type(v) for k, v in old.items()
                       if k not in ("reader_requests", "predictions"))
                or type(row["reader_requests"]) is not int or row["reader_requests"] < 0
                or set(row["predictions"]) != set(result)):
            raise ValueError("unexpected mixed-price input")
        roots = max(old["sources"], old["targets"])
        for w in WIDTHS:
            name = f"w{w}"
            curve = row["predictions"][name]
            for c, (a, b) in zip(curve, PRICES, strict=True):
                verify(c, a, b, old["sources"]+old["targets"])
            original = baseline[row["id"]][1][f"sink{w}"]
            if any(curve[0][k] != original[k] for k in ("events", "edges", "rounds")):
                raise ValueError("pure delivery price lost its control")
            directional = orders[name][i]
            if directional["lower"] != directional["upper"]:
                raise ValueError("expected a grounded optimum")
            optimum = directional["lower"]
            strengthened = [*curve, dict(alpha=0, beta=1, dual=optimum)]
            for c, summary in zip(curve, result[name], strict=True):
                a, b = c["alpha"], c["beta"]
                joint = joint_lower(curve, roots, a, b)
                floor = joint_lower(strengthened, roots, a, b)
                ceiling = min((a+b)*optimum, *(a*x["items"]+b*x["events"] for x in curve))
                if not c["dual"] <= joint <= floor <= ceiling <= c["paid"]:
                    raise ValueError("inconsistent cross-price certificate")
                summary.update({k: c[k] for k in FIELDS if k != "max_roles"})
                summary.update(joint=joint, stronger=floor, ceiling=ceiling)
                summary["max_roles"] = max(summary["max_roles"], c["max_roles"])
                summary["alpha"], summary["beta"] = a, b
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(required=True, dest="action")
    private = commands.add_parser("forecast")
    for name in ("source", "store", "reader", "original", "expanded"):
        private.add_argument(name, type=Path)
    check = commands.add_parser("report")
    check.add_argument("--receipts", type=Path, default=RESULTS / "sink" / "prices.jsonl")
    args = parser.parse_args()
    if args.action == "forecast":
        args.group, args.policy, args.prices = "both", "meeting", None
        for row in wdbench(args, None, evaluate=replay):
            print(json.dumps(row, sort_keys=True), flush=True)
    else:
        print(json.dumps(report(lines(args.receipts)), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
