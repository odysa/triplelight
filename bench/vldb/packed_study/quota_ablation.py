#!/usr/bin/env python3
"""Diagnostic views-only optimization after the prospective quota campaign."""
import argparse
from collections import Counter
import json
from pathlib import Path

from check_quota import verify
from check_terminal import sources
from output_schedule import Trace
from quota_inputs import NEW, prepared
from stream_certificate import require
from terminal_audit import boundary
from terminal_quota import compare, optimum
from terminal_schedule import schedule, summarize


def adversary():
    first = boundary()
    # Follow the first long span by another. The final 6171 bytes create room
    # for two more views by replacing a fragmented body append with one view.
    long = 374
    starts = range(long, long+12, 2)
    order = [0, *starts, *range(1, long), *(i+1 for i in starts)]
    origin = len(first.arrival)
    times = [None]*len(order)
    for t, index in enumerate(order, origin):
        times[index] = t
    widths = list(first.sizes)+[548]*len(order)
    for i in range(395, 427, 2):
        widths[i] = 164
    for start in starts:
        widths[origin+start+1] = 164
    widths[origin+long-1] = 6207
    return Trace(first.arrival+tuple(times), tuple(widths))


def without_calls(source):
    fixed = schedule(source)
    early = schedule(source, ends={g.last for g in fixed[0]})
    base = summarize(source, "baseline", fixed)
    free = dict(base, calls=base["views"]+2)
    result = dict(baseline=free, fixed=optimum(source, fixed, free),
                  early=optimum(source, early, free))
    verify(source, fixed, early, result)
    options = [result[k] for k in ("fixed", "early") if result[k]["feasible"]]
    return min(options, key=lambda row: (row["inserted"], row["calls"], row["views"]))


def report():
    totals = Counter()
    changes = {}

    def inspect(label, source):
        policy = compare(source, verify)
        base, both = policy["baseline"], policy["both"]
        free = without_calls(source)
        require(free["views"] <= base["views"] and free["inserted"] <= both["inserted"],
                "weaker relaxation")
        totals["cases"] += 1
        totals["strict_copy_saving"] += int(free["inserted"] < both["inserted"])
        totals["request_violations"] += int(free["calls"] > base["calls"])
        if (free["inserted"], free["calls"], free["views"]) != (
                both["inserted"], both["calls"], both["views"]):
            changes[label] = dict(frames=len(source.sizes), baseline=base,
                                  both=both, relaxed=free)

    for _, name, source, _ in sources():
        inspect(name, source)
    for name in NEW:
        inspect(name, prepared(name))
    inspect("additional-adversary", adversary())
    return dict(totals=totals, changes=changes)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    destination = parser.add_mutually_exclusive_group(required=True)
    destination.add_argument("--record", type=Path)
    destination.add_argument("--verify", type=Path)
    args = parser.parse_args()
    output = report()
    if args.record:
        with args.record.open("x") as f:
            json.dump(output, f, indent=2)
    else:
        require(output == json.loads(args.verify.read_bytes()), "different views-only diagnostics")
    print(output["totals"])
