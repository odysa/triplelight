#!/usr/bin/env python3
"""Compare the four captured HTTP workloads, keeping failed and empty cases in the report."""
import argparse
from collections import Counter
import json
from pathlib import Path
from statistics import median

from audit import read, require
from http_audit import summary
from inputs import CAPTURED

CONTROLS = ("host", "release", "arms", "threads", "build_mib", "cache_mib",
            "timeout_s", "batch_timeout_s", "warm", "trials")


def matched_trials(records, key):
    trials = {}
    for start in records:
        calls = start["modes"]["http"]["queries"][key]
        if any(c["status"] != "completed" for c in calls):
            return None
        trials.setdefault(start["trial"], {})[start["arm"]] = dict(
            first_ms=calls[0]["ns"] / 1e6, warm_median_ms=median(c["ns"] for c in calls[2:]) / 1e6)
    return list(trials.values())


def compare(panels):
    controls = None
    spans, suites, totals = [], {}, {}
    paired = 0
    for data in panels:
        plan, records = data["plan"], data["records"]
        suite = plan["suite"]
        require(suite in CAPTURED and suite not in suites, "unexpected or duplicate capture")
        checked = summary(data)
        current = {name: plan[name] for name in (*CONTROLS, plan["arms"][1])}
        if controls is None:
            controls = current
        require(current == controls, "host, release or controls changed")
        spans.append((records[0]["start_ns"], records[-1]["end_ns"]))
        outcomes = {arm: r["http"]["all"]["outcomes"] for arm, r in checked.items()}
        for arm, counts in outcomes.items():
            totals.setdefault(arm, Counter()).update(counts)
        rows = {}
        for key in plan["order"]:
            ref = plan["references"][key]
            calls = {arm: r["queries"][key]["all"]["outcomes"] for arm, r in checked.items()}
            trials = matched_trials(records, key)
            paired += trials is not None
            rows[key] = dict(rows=ref["typed"][0], ordered=ref["ordered"], outcomes=calls, paired_ms=trials)
        suites[suite] = dict(source=plan["source"], outcomes=outcomes, queries=rows)
    require(set(suites) == set(CAPTURED), "all four captured suites required")
    spans.sort()
    require(all(a[1] <= b[0] for a, b in zip(spans, spans[1:])), "overlapping suites")
    n = sum(len(s["queries"]) for s in suites.values())
    attempts = n * controls["trials"] * (controls["warm"] + 2)
    require(all(sum(c.values()) == attempts for c in totals.values()), "missing call outcomes")
    return dict(controls=controls, queries=n, paired_queries=paired, attempts_per_arm=attempts,
                outcomes=totals, suites=suites)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("panels", type=Path, nargs=4, help="one directory or .json.gz per captured suite")
    args = cli.parse_args()
    print(json.dumps(compare(read(path) for path in args.panels), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
