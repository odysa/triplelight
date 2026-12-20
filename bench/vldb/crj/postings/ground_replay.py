"""Execute a private optimal certificate and its advised permutation from fresh cursors."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
from struct import Struct

from ..oracle.replay import verdict
from ..prefixes.flow import Checked
from .ground_dispatch import WIDTHS, replay, report as grounded
from .report import RESULTS, lines
from .spokes import Counts, Seed, _Pivot, run
from .wdbench import wdbench

WORDS = Struct("<QQQ")


def _open(streams, root, adj, length, width, c):
    if root not in streams:
        cursor = streams[root] = Seed(root, adj)
        for _ in range(length):
            if cursor.done:
                raise ArithmeticError("allocated beyond the physical stream")
            v, _ = cursor.advance(width)
            c.edges += v is not None
            c.events += 1
    return streams[root]


def execute(graph, plus, inverse, width, rows, expected, plan, order):
    """Never give the verifier a prior fact until it has proved it independently."""
    a, b = graph.orient(inverse)
    sources, targets, answers = {}, {}, {}
    ordinals = {p: i for i, p in enumerate(rows)}
    c = Counts()
    commitment = sha256()
    for pair in order:
        if pair not in ordinals or pair in answers:
            raise ValueError("invalid permutation")
        s, t = pair
        x, y = plan.forward[s], plan.reverse[t]
        commitment.update(WORDS.pack(ordinals[pair], x, y))
        f = _open(sources, s, a, x, width, c)
        r = _open(targets, t, b, y, width, c)
        value = graph.free(s, t, plus)
        if value is None:
            proof = verdict(f, r, not f.arrived.isdisjoint(r.arrived))
            if proof is None:
                proof = _Pivot(sources, targets, answers, c, "both").decide(f, r)
            if proof is None:
                raise ArithmeticError("missing physical or earlier proof")
            value = proof[1]
        answers[pair] = value
    if c.events != plan.cost or answers != expected or len(answers) != len(rows):
        raise ArithmeticError("incorrect ordered proof, cost or coverage")
    del sources, targets, answers, ordinals
    paired, actual, _ = run(graph, order, plus, inverse, width)
    if expected != actual or not c.events <= paired.events <= 2*c.events:
        raise ArithmeticError("advised paired schedule disagreement")
    return dict(plan_sha256=commitment.hexdigest(), events=c.events, edges=c.edges, relayed=c.relayed,
                sealed=c.sealed, rect_yes=c.rect_yes, rect_no=c.rect_no,
                paired_events=paired.events, paired_edges=paired.edges)


def _evaluate(graph, obj, solver, **_):
    witnesses = {}

    def witness(width, rows, expected, plan, order):
        witnesses[f"w{width}"] = execute(
            graph, obj["plus"], obj["inverse"], width, rows, expected, plan, order)

    return replay(graph, obj, solver, witness=witness) | {"witnesses": witnesses}


def forecast(args, expected):
    args.policy, args.group, args.prices = "meeting", "both", None
    reader = wdbench(args, Checked(args.flow.resolve(strict=True)), evaluate=_evaluate)
    for row, original in zip(reader, expected, strict=True):
        witnesses = row.pop("witnesses")
        # The independent paired execution may read additional adjacency pages.
        if row | {"reader_requests": original["reader_requests"]} != original:
            raise ValueError("private optimization differs from published receipts")
        yield {k: row[k] for k in ("id", "demand_sha256", "trace_sha256")} | {"witnesses": witnesses}


def report(receipts, expected):
    reference = grounded(expected)
    result = {f"w{w}": [] for w in WIDTHS}
    keys = ("events", "edges", "sealed", "relayed", "rect_yes", "rect_no", "paired_events", "paired_edges")
    for i, (row, original) in enumerate(zip(receipts, expected, strict=True)):
        identity = {k: original[k] for k in ("id", "demand_sha256", "trace_sha256")}
        if (set(row) != {*identity, "witnesses"} or any(row[k] != v for k, v in identity.items())
                or set(row["witnesses"]) != set(result)):
            raise ValueError("witness identities disagree")
        for name, v in row["witnesses"].items():
            c = reference[name][i]
            if (set(v) != {*keys, "plan_sha256"} or not isinstance(v["plan_sha256"], str)
                    or not re.fullmatch("[0-9a-f]{64}", v["plan_sha256"])
                    or any(type(v[k]) is not int or v[k] < 0 for k in keys)
                    or not v["edges"] <= v["events"] == c["lower"] == c["upper"]
                    or not v["rect_yes"] <= v["relayed"] <= original["positive"]
                    or not v["rect_no"] <= v["sealed"] <= original["pairs"]-original["positive"]
                    or v["paired_events"] % 2 or v["paired_edges"] > v["paired_events"]
                    or not v["events"] <= v["paired_events"] <= 2*v["events"]):
                raise ValueError("invalid order or execution counters")
            result[name].append(v)
    return {w: {k: sum(v[k] for v in rows) for k in keys} for w, rows in result.items()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(required=True, dest="action")
    private = commands.add_parser("forecast")
    for name in ("source", "store", "reader", "original", "expanded", "flow"):
        private.add_argument(name, type=Path)
    check = commands.add_parser("report")
    check.add_argument("--receipts", type=Path, default=RESULTS / "sink" / "witnesses.jsonl")
    args = parser.parse_args()
    expected = lines(RESULTS / "sink" / "ground.jsonl")
    if args.action == "forecast":
        for row in forecast(args, expected):
            print(json.dumps(row, sort_keys=True), flush=True)
    else:
        print(json.dumps(report(lines(args.receipts), expected), sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
