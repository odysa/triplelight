#!/usr/bin/env python3
"""Check quota forecasts against sorted marginal costs and byte-address replay."""
import argparse
from collections import Counter, defaultdict
import gzip
import json
from pathlib import Path

from check_output import RESULTS
from check_terminal import sources
from pos_stream import digest
from quota_inputs import NEW, prepared
from stream_certificate import require
from terminal_audit import audit, ranges
from terminal_quota import compare


def solve(trace, groups, original):
    """Independent materialized greedy oracle using physical byte extents."""
    requested, fragments, copied = 2, 0, 0
    chosen, deferred = set(), []
    for g in groups:
        size = (g.last-g.first)*36
        payload = sum(trace.sizes[g.first:g.last])-size
        for side, (pages, before, suffix) in enumerate((
                (g.body, payload, trace.sizes[g.last]-36), (g.entries, size, 36))):
            key = (g.last, side)
            direct = len(ranges(pages, before))+1
            held = len(ranges(pages, before+suffix)) if g.copied else direct
            if direct <= held:
                chosen.add(key)
            else:
                cost = (direct-1)//64-(held-1)//64
                deferred.append((-suffix, cost, key))
            requested += (min(direct, held)+63)//64
            fragments += min(direct, held)
            copied += before+suffix*int(key not in chosen)
    if fragments > original["views"] or requested > original["calls"]:
        return None, None
    for negative, extra, key in sorted(deferred, key=lambda row: row[:2]):
        if fragments < original["views"] and requested+extra <= original["calls"]:
            chosen.add(key)
            requested += extra
            fragments += 1
            copied += negative
    return dict(calls=requested, views=fragments, inserted=copied), chosen


def verify(trace, fixed, early, result):
    for label, plan in (("fixed", fixed), ("early", early)):
        groups = plan[0]
        expected, selected = solve(trace, groups, result["baseline"])
        row = result[label]
        require(row["feasible"] == (selected is not None), "different refusal")
        if expected is not None:
            require(all(row[k] == value for k, value in expected.items()), "different greedy result")
            ties = list(row["ties"])

            def chosen(g, side):
                pages = g.entries if side else g.body
                suffix = 36 if side else trace.sizes[g.last]-36
                length = (g.last-g.first)*36
                prior = length if side else sum(trace.sizes[g.first:g.last])-length
                direct = len(ranges(pages, prior))+1
                full = len(ranges(pages, prior+suffix)) if g.copied else direct
                take = direct <= full
                if not take:
                    k = int(full % 64 == 0)
                    threshold = row["cutoffs"][k]
                    take = suffix > threshold or (suffix == threshold and ties[k] > 0)
                    if take and suffix == threshold:
                        ties[k] -= 1
                require(take == ((g.last, side) in selected), "different selected span")
                return take

            audit(trace, groups, label, dict(row, denied=0, guarded_bytes=0), choose=chosen)
            require(not any(ties), "unconsumed histogram threshold")


def report():
    record = RESULTS/"vldb-pos-terminal-v1/certificate.json.gz"
    earlier = json.loads(gzip.decompress(record.read_bytes()))["inputs"]
    totals = defaultdict(lambda: defaultdict(Counter))
    inputs = {}

    def capture(group, label, source):
        plans = compare(source, verify)
        if label in earlier:
            for key, prior in (("baseline", "baseline"), ("guard", "guarded")):
                old = earlier[label]["plans"][prior]
                require(all(plans[key][k] == old[k] for k in ("calls", "views", "inserted")),
                        "different historical control")
        raw = b"".join(t.to_bytes(4, "little")+s.to_bytes(2, "little")
                       for t, s in zip(source.arrival, source.sizes, strict=True))
        inputs[label] = dict(stage=group, frames=len(source.sizes), sha256=digest(raw), plans=plans)
        for mode, row in plans.items():
            total = totals[group][mode]
            if not row.get("feasible", True):
                total["refusals"] += 1
                continue
            for k in ("calls", "views", "inserted", "submitted", "additional_views", "additional_calls"):
                total[k] += row[k]
            for k in ("calls", "views", "inserted"):
                total[k+"_higher"] += int(row[k] > plans["baseline"][k])
                total[k+"_lower"] += int(row[k] < plans["baseline"][k])
            total["early"] += int(row.get("layout") == "early")
            total["accepted"] += 1

    for stage, label, source, _ in sources():
        capture("seen" if stage == "transfer" else stage, label, source)
    require(inputs.keys() == earlier.keys(), "missing archived case")
    for label in NEW:
        capture("fresh", label, prepared(label))
    return dict(inputs=inputs, totals=totals)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    option = parser.add_mutually_exclusive_group(required=True)
    option.add_argument("--record", type=Path)
    option.add_argument("--verify", type=Path)
    args = parser.parse_args()
    result = report()
    if args.record:
        with args.record.open("xb") as f:
            f.write(gzip.compress(json.dumps(result, indent=2).encode(), mtime=0))
    else:
        require(result == json.loads(gzip.decompress(args.verify.read_bytes())),
                "changed quota release")
    for stage, plans in result["totals"].items():
        print(stage, *(plans[m]["inserted"] for m in ("baseline", "fixed", "both")))
