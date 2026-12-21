#!/usr/bin/env python3
"""Verify journal charges and compare per-run caps with fixed and departure prices."""
import argparse
from collections import Counter
import json
from pathlib import Path

from check_output import RESULTS, original
from departure_bound import MODES, SCALE, Problem
from departure_replay import VERSION, parse
from output_schedule import ENTRY, Trace
from pos_oracle import greedy
from pos_stream import CONTROLS, digest
from stream_certificate import SCENARIOS, require
from writer_replay import parse as writers

PHYSICAL = {"inline": "local-ordered", "unpriced": "ordered",
            "light": "light-ordered", "heavy": "heavy-ordered"}


def check_point(problem, mode, row):
    p = row["price"]
    require((problem.budget, problem.capacity, sum(problem.arrivals(mode))) ==
            (row["budget"], row["capacity"], row["mass"]), "wrong physical geometry")
    require(row["value"] == problem.point(mode, p).value
            and row["value"] >= problem.point(mode, p+1).value
            and (not p or row["value"] >= problem.point(mode, p-1).value),
            "unverified scalar witness")


def arm(trace, measured, forecast):
    observed = measured["observed"]
    comparison = dict(capacity=measured["capacity"], historical_cut=measured["lower"],
                      observed=observed)
    evidence = {}
    for capped, label in ((False, "relaxed"), (True, "cap")):
        problem = Problem(trace, capped=capped)
        result = evidence[label] = {}
        for mode in MODES:
            value, price = problem.search(mode)
            lower = max(problem.capacity, -(-value//SCALE))
            require(lower <= observed and value <= forecast[mode]["value"],
                    "invalid capped dominance")
            if capped:
                require(value == forecast[mode]["value"], "inconsistent scalar maxima")
            result[mode] = dict(value=value, price=price, lower=lower)
            comparison[label+"_"+mode] = lower
        for fixed_only, policy in ((True, "fixed"), (False, "joint")):
            witness = problem.joint(observed, fixed_only=fixed_only)
            require(witness["lower"] <= observed, "invalid joint witness")
            comparison[label+"_"+policy] = witness["lower"]
            result[policy] = witness
    return dict(comparison=comparison, **evidence)


def evidence(directory):
    history = json.loads((RESULTS/"vldb-pos-pool-v1/certificate.json").read_bytes())["bounds"]
    cases, totals = {}, Counter()
    vetoes = verified = 0
    for graph in CONTROLS:
        old = (RESULTS/"vldb-pos-forecast-v1"/(graph+".json")).read_bytes()
        prior = json.loads(old)
        record = json.loads((directory/(graph+".json")).read_bytes())
        require(record["version"] == VERSION and record["graph"] == graph
                and record["prior_sha256"] == digest(old)
                and all(record[k] == prior[k] for k in ["input_bytes", "input_sha256", "rows"]),
                "changed receipt")
        reports = parse(record["raw"], prior)
        original_runs = writers(prior["raw"], prior["rows"])
        journal = RESULTS/"vldb-pos-journal-v1"/graph/"receipt.json"
        frames = original(graph, json.loads(journal.read_bytes())["snapshot"])[0]
        for name, report in reports.items():
            selected = set() if name == "inline" else greedy(frames, *SCENARIOS[name])
            trace = Trace(tuple(f.physical for f in frames),
                          tuple(ENTRY+(22 if i in selected else f.local)
                                for i, f in enumerate(frames)))
            problem = Problem(trace, capped=True)
            for mode, row in report.items():
                check_point(problem, mode, row)
                verified += 1
            if name not in PHYSICAL:
                continue
            key = graph+"/"+PHYSICAL[name]
            old = original_runs[name]
            if not old["scalar"]["accepted"]:
                require(key not in history, "previously admitted")
                vetoes += 1
                continue
            measured = history[key]
            require(measured["observed"] == min(old["scalar"]["runs"], old["pool"]["runs"]),
                    "feasible reference changed")
            cases[key] = arm(trace, measured, report)
            totals.update(cases[key]["comparison"])
    require(cases.keys() == history.keys(), "incomplete measurement set")
    return dict(cases=cases, summary=dict(totals=totals, vetoes=vetoes, verified=verified))


if __name__ == "__main__":
    runner = argparse.ArgumentParser(description=__doc__)
    runner.add_argument("directory", type=Path)
    save = runner.add_mutually_exclusive_group(required=True)
    save.add_argument("--record", type=Path)
    save.add_argument("--verify", type=Path)
    args = runner.parse_args()
    report = evidence(args.directory)
    if args.record:
        with args.record.open("x") as out:
            json.dump(report, out, indent=2)
    else:
        require(report == json.loads(args.verify.read_bytes()), "different witnesses")
    print(json.dumps(report["summary"]))
