#!/usr/bin/env python3
"""Forecast pressure policies on a verified journal or one registered generator."""
import argparse
import json
from pathlib import Path

from admission_inputs import REGIMES, encode, generate
from admission_model import POLICIES
import buffer_audit
from pool_model import PAGE, PAGES, SLOTS
from pos_stream import WD_ROWS, digest
from stream_certificate import require
from writer_replay import ARMS, forecast, synthetic

VERSION = "pos-admission-v1"
STRESS = "synthetic-96x512"
FIELDS = ("chains", "runs", "calls", "direct", "bypass", "pressure", "oversized", "inserted",
          "grants", "active", "peak", "views", "longest", "batches", "inspected", "second")


def parse(raw, rows, inline):
    n = (rows+255)//256
    arms = ("inline",) if inline else ARMS
    lines = raw.splitlines()
    require(len(lines) == 2*len(POLICIES)*len(arms), "incorrect admission transcript size")
    events = iter(lines)
    output = {}
    for name in arms:
        plans = output[name] = {}
        for mode in POLICIES:
            for admit in range(2):
                tokens = next(events).split()
                require(tokens[:4] == ["output_admission", "scenario="+name, "policy="+mode,
                                       "admit="+str(admit)] and len(tokens) == len(FIELDS)+4,
                        "incorrect event order")
                row = plans[mode+str(admit)] = {}
                for field, token in zip(FIELDS, tokens[4:], strict=True):
                    key, value = token.split("=")
                    require(key == field and value.isascii() and value.isdecimal(),
                            "invalid counter")
                    row[key] = int(value)
                (chains, runs, calls, direct, bypass, pressure, oversized, inserted, grants,
                 active, peak, views, longest, batches, inspected, second) = row.values()
                spans = 2*(runs-direct)
                require(chains == plans["size0"]["chains"] and bypass <= direct <= runs <= n
                        and (admit or not bypass) and runs == chains+pressure+oversized+bypass
                        and active <= SLOTS and peak <= PAGES and peak <= grants
                        and spans <= views <= grants and longest <= min(PAGES, views)
                        and calls == batches + 2*direct + 2
                        and spans <= batches <= spans+(views-spans)//64
                        and (batches == spans) == (longest <= 64)
                        and inserted <= PAGE*grants <= inserted+spans*(PAGE-1)
                        and (pressure+bypass) <= inspected <= (pressure+bypass)*(SLOTS+admit)
                        and second <= inspected and (mode in ("two", "future") or not second),
                        "inconsistent admission accounting")
    return output


def run(exe, journal=None, generator=None):
    if journal is not None:
        receipt = json.loads((journal/"receipt.json").read_bytes())
        proof = buffer_audit.verify(journal, exe, None)
        require(proof["verified_lines"] == 73, "earlier journal checks incomplete")
        rows = receipt["snapshot"]["rows"]
        source = buffer_audit.unpack(journal/"frames.gz", buffer_audit.geometry(receipt["snapshot"]))
        graph = receipt["graph"]
        expected = receipt["journal"]["raw"]["sha256"]
        scope = "journal"
    elif generator == STRESS:
        rows, source, graph, scope = WD_ROWS, synthetic(WD_ROWS), STRESS, "stress"
        expected = None
    else:
        trace = generate(generator)
        rows, graph, source, scope = 256*len(trace.sizes), generator, [encode(trace)], "holdout"
        expected = digest(source[0])
    option = "--admission" if journal else "--admission-inline"
    result = forecast(exe, rows, source, option)
    result.update(version=VERSION, graph=graph, scope=scope)
    if expected is not None:
        require(expected == result["input_sha256"], "input changed")
    parse(result["raw"], rows, journal is None)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    parser.add_argument("output", type=Path)
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--journal", type=Path)
    inputs.add_argument("--generator", choices=(*REGIMES, STRESS))
    args = parser.parse_args()
    with args.output.open("x") as stream:
        try:
            record = run(args.executable.resolve(strict=True), args.journal, args.generator)
        except Exception as problem:
            json.dump(dict(failure=type(problem).__name__), stream)
            raise
        json.dump(record, stream, indent=2)
