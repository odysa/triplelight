"""Parse and independently verify the registered materialization panel.

Receipt ordering is part of the contract. Rebuild the input sets from the
plan, predict logical rows and run sizes independently of the executor
and separate those constraints from allocator-sensitive observations.
"""
import argparse
from collections import Counter
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path

from .scope_plan import ORDERS, controls, panel, render

FIELDS = (
    "index status rows typed sequence probes joins held_rows held_bytes input_rows input_bytes "
    "pair_bytes materialized materialized_bytes admitted peak_reserved reserved unwound refusals "
    "refused written peak_disk aborted live cleanup saturated dirty"
).split()
ROOT = Path(__file__).resolve().parents[2] / "results/runtime-accounting/stream"


def require(valid, reason):
    if not valid:
        raise ValueError(reason)


def capture(text):
    out = ["\t".join(FIELDS)]
    for line in text.splitlines():
        _, sep, data = line.partition("scope-check ")
        if sep:
            values = data.split()
            require(len(values) == len(FIELDS), "malformed receipt")
            out.append("\t".join(values))
    return "\n".join(out)+"\n"


def sizes(shape):
    leaves, out = shape.counts()
    local = [(n, r) for n, r in zip(leaves[:-1], out[1:], strict=True)]
    records = [a+b for a, b in local if a*b > 64]
    return dict(
        depth=len(leaves),
        rows=out[0],
        boundary=sum(leaves)+sum(leaves[:-1])+2*sum(out[:-1])+out[0],
        all_rows=sum(leaves),
        local=max(a+b for a, b in local),
        held=dict(outer=sum(leaves[:-1]), inner=leaves[-2], count=min(leaves[-2:])),
        pos=sum(n > 0 for n in leaves[-2:]),
        written=sum(records),
        peak_disk=max(records, default=0),
    )


def checkpoints(item, expected):
    order = item["order"]
    if order == "off":
        require(not any(item[key] for key in FIELDS[5:12]), "activation while disabled")
        return
    require(item["held_bytes"] >= 32*item["held_rows"], "waiting vector floor")
    require(item["input_bytes"] >= 32*item["input_rows"], "active vector floor")
    require(item["input_bytes"] >= item["pair_bytes"], "pair exceeds all inputs")
    if order != "outer":
        require(item["input_bytes"] == item["pair_bytes"], "waiting ancestor at inner join")
    if item["status"] != "ok":
        return
    pairs = expected["all_rows"] if order == "outer" else expected["local"]
    require(item["probes"] == (expected["pos"] if order == "count" else 0), "count work")
    require(item["joins"] == expected["depth"]-1, "join coverage")
    require(item["held_rows"] == expected["held"][order], "wrong suspended rows")
    require(item["input_rows"] == pairs, "wrong simultaneous rows")
    require(item["pair_bytes"] >= 32*expected["local"], "missing local inputs")
    require(item["input_bytes"] >= item["held_bytes"], "incomplete residency samples")


def verify_one(item, ticket, expected):
    case, _, kernel, mode, order, quota, prediction = ticket
    item.update(case=case, kernel=kernel, mode=mode, order=order, quota=int(quota))
    require(item["status"] == prediction, "unexpected status")
    require(item["sequence"] == 1, "status or order differs from the ordinary evaluator")
    require(item["typed"] == int(prediction == "ok"), "result bag or error payload")
    require(item["rows"] == (expected["rows"] if prediction == "ok" else 0), "wrong rows")
    require(not any(item[k] for k in ("live", "reserved", "cleanup", "dirty", "saturated")),
            "leak or saturated accounting")
    require(item["peak_reserved"] <= item["quota"], "reservation quota")
    require(max(item["peak_reserved"], item["unwound"]) <= item["admitted"], "reservation total")
    require(max(item["peak_disk"], item["aborted"]) <= item["written"], "scratch total")
    require(item["materialized_bytes"] == 32*item["materialized"], "non-unary payload")
    checkpoints(item, expected)
    if prediction == "ok":
        require(item["materialized"] == expected["boundary"], "operator-boundary count")
        for key in ("written", "peak_disk"):
            rows = 0 if kernel == "memory" else expected[key]
            minimum = 2 if kernel == "packed" else 16
            require(minimum*rows <= item[key] <= 16*rows, "scratch bytes outside codec bounds")
    else:
        require(item["written"] == 0, "failure wrote a run")
        if kernel == "small":
            require(not item["joins"], "reached blocking join before input refusal")
        elif order != "off":
            require(item["joins"] == 1, "did not fail at the first join")


def records(text):
    first, *lines = text.splitlines()
    require(first.split("\t") == FIELDS, "wrong columns")
    forecasts = {shape.name: sizes(shape) for shape, *_ in controls()}
    tickets = list(panel())
    require(len(lines) == len(tickets), "incomplete panel")
    for i, (line, ticket) in enumerate(zip(lines, tickets, strict=True)):
        values = line.split("\t")
        require(len(values) == len(FIELDS), "truncated row")
        item = {}
        for key, value in zip(FIELDS, values, strict=True):
            if key == "status":
                item[key] = value
            else:
                require(value.isascii() and value.isdigit() and 0 <= int(value) < 2**64, "unsigned field")
                item[key] = int(value)
        require(item["index"] == i, "reordered receipt")
        try:
            verify_one(item, ticket, forecasts[ticket[0]])
        except ValueError as exc:
            raise ValueError(f"attempt {i}: {exc}") from exc
        yield item


def summarize(group):
    completed = [r for r in group if r["status"] == "ok"]
    totals = ("rows", "probes", "joins", "written", "admitted", "materialized",
              "unwound", "refusals", "refused")
    peaks = ("held_rows", "held_bytes", "input_rows", "input_bytes", "pair_bytes",
             "peak_disk", "peak_reserved")
    return dict(
        attempts=len(group),
        outcomes=dict(Counter(r["status"] for r in group)),
        totals={key: sum(r[key] for r in group) for key in totals},
        maxima={key: max(r[key] for r in group) for key in peaks},
        successful_over_quota=sum(r["input_bytes"] > r["quota"] for r in completed),
        successful_above_reserved=sum(r["input_bytes"] > r["peak_reserved"] for r in completed),
    )


def report(text):
    rows = list(records(text))
    names = list(dict.fromkeys(r["case"] for r in rows))
    orders = {k: summarize([r for r in rows if r["order"] == k]) for k in ORDERS}
    kernels = {k: summarize([r for r in rows if r["kernel"] == k]) for k in sorted({r["kernel"] for r in rows})}
    groups = {}
    for name in names:
        modes = {}
        for order in ORDERS[1:]:
            subset = [r for r in rows if r["case"] == name and r["order"] == order and r["status"] == "ok"]
            def bounds(key):
                return [min(r[key] for r in subset), max(r[key] for r in subset)]
            require(len({(r["held_rows"], r["input_rows"]) for r in subset}) == 1, "logical costs changed")
            modes[order] = dict(completed=len(subset), input_rows=subset[0]["input_rows"],
                                held_rows=subset[0]["held_rows"], input_capacity=bounds("input_bytes"),
                                held_capacity=bounds("held_bytes"), pair_capacity=bounds("pair_bytes"))
        ratio = Fraction(modes["outer"]["input_rows"], modes["inner"]["input_rows"])
        groups[name] = dict(input_ratio=str(ratio), modes=modes)
    return dict(attempts=len(rows), outcomes=dict(Counter(r["status"] for r in rows)),
                orders=orders, kernels=kernels, cases=groups, plan_sha256=sha256(render().encode()).hexdigest(),
                receipt_sha256=sha256(text.encode()).hexdigest())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture", type=Path, help="raw cargo output, extract TSV and exit")
    parser.add_argument("--receipt", type=Path, default=ROOT/"scope.tsv")
    args = parser.parse_args()
    if args.capture:
        print(capture(args.capture.read_text()), end="")
    else:
        require((ROOT/"scope-plan.tsv").read_text() == render(), "changed registration")
        print(json.dumps(report(args.receipt.read_text()), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
