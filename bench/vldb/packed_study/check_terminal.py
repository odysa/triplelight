#!/usr/bin/env python3
"""Run terminal-view forecasts and verify output coverage and bytes independently."""
import argparse
from collections import Counter, defaultdict
import gzip
import json
from pathlib import Path

from admission_inputs import REGIMES
from admission_model import simulate
from check_admission import BASE, CONTROLS, RESULTS, cases
from pos_stream import digest
from stream_certificate import require
from terminal_audit import audit, boundary
from terminal_inputs import PANELS, trace
from terminal_schedule import compare


def sources():
    prior = RESULTS/"vldb-pos-admission-v1"
    for graph in (*CONTROLS, *REGIMES):
        for cell, label, source, plans in cases(prior, graph):
            yield ("previous" if cell == "holdout" else cell), label, source, plans[BASE]
    for name in PANELS:
        source = trace(name)
        yield "transfer", name, source, simulate(source, "size", False)
    source = boundary()
    yield "boundary", "64-plus-one", source, simulate(source, "size", False)


def report():
    totals = defaultdict(lambda: defaultdict(Counter))
    inputs = {}
    fields = {"pairs": "runs", "calls": "calls", "inserted": "inserted",
              "pressure": "pressure", "oversized": "oversized", "grants": "grants",
              "peak": "peak", "active": "active"}
    for stage, label, source, old in sources():
        plans = compare(source, audit)
        base = plans["baseline"]
        require(all(base[k] == old[v] for k, v in fields.items()), "different reference forecast")
        require(base["views"] == old["views"]+2*old["direct"], "different reference extents")
        stream = b"".join(t.to_bytes(4, "little")+size.to_bytes(2, "little")
                          for t, size in zip(source.arrival, source.sizes, strict=True))
        inputs[label] = dict(group=stage, frames=len(source.sizes), tags=digest(stream),
                             bytes=sum(source.sizes), plans=plans)
        for mode, row in plans.items():
            result = totals[stage][mode]
            for key, value in row.items():
                if key in ("peak", "active", "longest"):
                    result[key] = max(result[key], value)
                elif key != "ends":
                    result[key] += value
            for key in ("calls", "inserted", "views"):
                result[key+"_higher"] += int(row[key] > base[key])
                result[key+"_lower"] += int(row[key] < base[key])
            result["cases"] += 1
    require({k: plans["baseline"]["cases"] for k, plans in totals.items()} ==
            dict(measured=21, extra=12, veto=9, previous=4, transfer=4, boundary=1),
            "missing terminal panels")
    return dict(totals=totals, inputs=inputs)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    option = parser.add_mutually_exclusive_group(required=True)
    option.add_argument("--record", type=Path)
    option.add_argument("--verify", type=Path)
    args = parser.parse_args()
    results = report()
    if args.record:
        with args.record.open("xb") as f:
            f.write(gzip.compress(json.dumps(results, indent=2).encode(), mtime=0))
    else:
        require(results == json.loads(gzip.decompress(args.verify.read_bytes())),
                "different terminal reports")
    for stage, plans in results["totals"].items():
        print(stage, *(plans[k]["inserted"] for k in ("baseline", "guarded")))
