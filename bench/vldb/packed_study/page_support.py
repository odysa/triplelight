#!/usr/bin/env python3
"""Independent neighboring-support replay using bounded lookahead and actual event times."""
import argparse
import json
from pathlib import Path

import buffer_audit
from page_forecast import VERSION as PRICING, parse
from pos_stream import digest
from stream_certificate import require
from writer_replay import forecast, synthetic

VERSION = "pos-page-support-v1"


def models(report):
    require(report["version"] == PRICING, "unrecognized pricing model")
    return [row for group in parse(report["raw"], report["rows"]).values()
            for row in group.values()]


def check(support, prices):
    require(support["version"] == VERSION and all(support[k] == prices[k]
            for k in ("input_bytes", "input_sha256", "rows", "graph")), "changed inputs")
    lines = support["raw"].splitlines()
    for i, (line, row) in enumerate(zip(lines, models(prices), strict=True)):
        values = tuple(map(int, line.split()))
        require(len(values) == 9 and values[:6] == (i//4, i%4, row["price"], row["cap"],
                row["virtual"], row["mass"]), "changed page support parameters")
        left, middle, right = values[6:]
        require(middle == row["value"] == max(left, middle, right), "unsupported optimum")


def run(exe, report, source):
    raw = report.read_bytes()
    prices = json.loads(raw)
    flags = tuple(str(r["price"]) for r in models(prices))
    rows = prices["rows"]
    data = (synthetic(rows) if source is None else
            buffer_audit.unpack(source, buffer_audit.geometry(prices)))
    result = forecast(exe, rows, data, flags)
    result.update(version=VERSION, graph=prices["graph"], prices_sha256=digest(raw))
    check(result, prices)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    parser.add_argument("prices", type=Path)
    parser.add_argument("output", type=Path)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--journal", type=Path, help="single frames.gz")
    source.add_argument("--synthetic", action="store_true")
    args = parser.parse_args()
    with args.output.open("x") as output:
        try:
            record = run(args.executable.resolve(strict=True), args.prices, args.journal)
        except Exception as exc:
            json.dump(dict(failure=type(exc).__name__), output)
            raise
        json.dump(record, output, indent=2)
