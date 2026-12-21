#!/usr/bin/env python3
"""Finite page upper and lower bounds on the authenticated completion permutation."""
import argparse
import json
from pathlib import Path

import buffer_audit
from pos_stream import WD_ROWS, digest
from stream_certificate import require
from writer_replay import ARMS, VERSION as FORECAST, forecast, parse as writers, synthetic

VERSION = "pos-page-forecast-v1"
SCALE = 1 << 46
SPACE = 496*512
FIELDS = ("cap", "virtual", "mass", "scale", "price", "value", "lower", "rounds", "peak")


def parse(raw, rows, inline=False):
    """Validate every ordered report and both sides of the scalar dual."""
    lines = raw.splitlines()
    arms = ARMS[:1] if inline else ARMS
    require(len(lines) == len(arms)*4, "incomplete page report")
    events = iter(lines)
    n = (rows+255)//256
    result = {}
    for name in arms:
        report = result[name] = {}
        for tax in (0, 512):
            for staged in (0, 1):
                tokens = next(events).split()
                require(tokens[:4] == ["page_price", "scenario="+name, f"tax={tax}",
                                       f"staged={staged}"] and len(tokens) == len(FIELDS)+4,
                        "unexpected page record")
                values = report[tax, staged] = {}
                for field, token in zip(FIELDS, tokens[4:], strict=True):
                    key, value = token.split("=")
                    require(field == key and value.isascii() and value.isdecimal(),
                            "invalid page field")
                    values[key] = int(value)
                cap, virtual, mass, scale, price, value, lower, rounds, peak = values.values()
                debit = 2*SPACE*mass
                limit = (n-virtual)*SCALE//debit if debit else 0
                require(int(n != 0) <= virtual <= cap <= lower <= n
                        and (tax+22+(36 if not tax else 0))*n <= mass
                        <= (tax+6171+(36 if not tax else 0))*n
                        and price <= limit < 1 << 22 and scale == SCALE
                        and virtual*SCALE <= value <= n*SCALE-price*debit
                        and lower == max(cap, -(-value//SCALE))
                        and rounds <= limit.bit_length() and peak <= min(n, SPACE//22+2)
                        and bool(rounds) == bool(limit) == bool(peak), "invalid page bound")
            direct, staged = report[tax, 0], report[tax, 1]
            require(direct["mass"] == staged["mass"] and direct["cap"] <= staged["cap"]
                    and direct["virtual"] <= staged["virtual"]
                    and direct["value"] <= staged["value"], "inconsistent page bounds")
        require(report[512, 0]["mass"] == report[0, 0]["mass"] + 476*n
                and all(report[0, f]["cap"] == report[512, f]["cap"] for f in (0, 1)),
                "inconsistent width accounting")
    return result


def validate(result, prior):
    require(result["version"] == VERSION and prior["version"] == FORECAST
            and all(result[k] == prior[k] for k in ("graph", "input_sha256", "input_bytes", "rows")),
            "wrong forecast or journal")
    rows = prior["rows"]
    upper = writers(prior["raw"], rows)
    for name, models in parse(result["raw"], rows).items():
        require(all(v["lower"] <= upper[name]["pool"]["runs"] for v in models.values()),
                "page bound exceeds a feasible schedule")


def run(exe, prior_path, directory):
    source = prior_path.read_bytes()
    prior = json.loads(source)
    if directory is None:
        graph = "synthetic-96x512"
        rows = WD_ROWS
        data = synthetic(rows)
    else:
        receipt = json.loads((directory/"receipt.json").read_bytes())
        buffer_audit.check(receipt)
        rows = receipt["snapshot"]["rows"]
        graph = receipt["graph"]
        data = buffer_audit.unpack(directory/"frames.gz", buffer_audit.geometry(receipt["snapshot"]))
        require(receipt["journal"]["raw"]["sha256"] == prior["input_sha256"],
                "journal changed")
    result = forecast(exe, rows, data, "--page-prices")
    result.update(version=VERSION, graph=graph, prior_sha256=digest(source))
    validate(result, prior)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    parser.add_argument("prior", type=Path)
    parser.add_argument("output", type=Path)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--journal", type=Path)
    source.add_argument("--synthetic", action="store_true")
    args = parser.parse_args()
    with args.output.open("x") as output:
        try:
            record = run(args.executable.resolve(strict=True), args.prior, args.journal)
        except Exception as exc:
            json.dump(dict(failure=type(exc).__name__), output)
            raise
        json.dump(record, output, indent=2)
