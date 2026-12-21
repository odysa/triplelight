#!/usr/bin/env python3
"""Authenticate and price compulsory occupancy at departures in the existing POS journal."""
import argparse
import json
from pathlib import Path

import buffer_audit
from departure_bound import MODES, SCALE
from output_schedule import POOL
from pos_stream import WD_ROWS, digest
from stream_certificate import require
from writer_replay import ARMS, VERSION as FORECAST, forecast, parse as writers, synthetic

VERSION = "pos-departure-v1"
FIELDS = ("capacity", "budget", "mass", "scale", "price", "value", "lower", "rounds", "peak")


def parse(raw, prior):
    """Check ordered rows, numeric ranges, price envelope and both feasible schedules."""
    lines = raw.splitlines()
    require(len(lines) == len(MODES)*len(ARMS), "incomplete departure forecast")
    events = iter(lines)
    forecasts = writers(prior["raw"], prior["rows"])
    result = {}
    n = (prior["rows"]+255)//256
    for name in ARMS:
        report = result[name] = {}
        old = forecasts[name]
        upper = min(old["scalar"]["runs"], old["pool"]["runs"])
        for mode in MODES:
            tokens = next(events).split()
            require(tokens[:3] == ["output_departure", "scenario="+name, "mode="+mode]
                    and len(tokens) == len(FIELDS)+3, "unexpected departure record")
            values = report[mode] = {}
            for key, token in zip(FIELDS, tokens[3:], strict=True):
                field, value = token.split("=")
                require(field == key and value.isascii() and value.isdecimal(),
                        "malformed departure field")
                values[key] = int(value)
            cap, budget, mass, scale, price, value, lower, rounds, peak = values.values()
            count = n if mode != "terminal" else n-old["bound"]["chains"]
            debit = 2*budget*mass
            limit = (n-cap)*SCALE//debit if debit else 0
            require(cap == old["bound"]["capacity"] and POOL-6207 < budget <= POOL
                    and 58*count <= mass <= 6207*count and scale == SCALE
                    and price <= limit < 1 << 22 and lower == -(-value//SCALE)
                    and cap*SCALE <= value <= n*SCALE-price*debit and lower <= upper
                    and rounds <= limit.bit_length() and peak <= min(n, POOL//58)
                    and bool(rounds) == bool(limit) == bool(peak), "invalid departure bound")
        require(report["quadratic"]["value"] >= report["bytes"]["value"]
                and report["bytes"]["mass"] == report["quadratic"]["mass"]
                and len({d["budget"] for d in report.values()}) == 1, "inconsistent prices")
    return result


def run(exe, prior_path, directory):
    source = prior_path.read_bytes()
    prior = json.loads(source)
    require(prior["version"] == FORECAST, "incorrect prior revision")
    if directory is None:
        rows = WD_ROWS
        graph = "synthetic-96x512"
        data = synthetic(rows)
    else:
        proof = buffer_audit.verify(directory, exe, None)
        journal = json.loads((directory / "receipt.json").read_bytes())
        rows = journal["snapshot"]["rows"]
        graph = journal["graph"]
        data = buffer_audit.unpack(directory/"frames.gz", buffer_audit.geometry(journal["snapshot"]))
        require(journal["journal"]["raw"]["sha256"] == prior["input_sha256"]
                and proof["verified_lines"] == prior["verified_lines"], "changed journal")
    require(graph == prior["graph"] and rows == prior["rows"], "wrong input")
    report = forecast(exe, rows, data, "--departure")
    report.update(version=VERSION, graph=graph, prior_sha256=digest(source))
    require(report["input_sha256"] == prior["input_sha256"]
            and report["input_bytes"] == prior["input_bytes"], "input digest changed")
    parse(report["raw"], prior)
    return report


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
            result = run(args.executable.resolve(strict=True), args.prior, args.journal)
        except Exception as exc:
            json.dump(dict(failure=type(exc).__name__), output)
            raise
        json.dump(result, output, indent=2)
