#!/usr/bin/env python3
"""Verify every admission decision's counters from independently reconstructed traces."""
import argparse
from collections import Counter, defaultdict
import gzip
import json
from pathlib import Path

from admission_inputs import REGIMES, encode, generate
from admission_model import simulate
from admission_replay import STRESS, VERSION, parse
from check_departure import PHYSICAL
from check_output import RESULTS, original
from departure_replay import parse as departures
from output_schedule import ENTRY, Trace
from pos_oracle import greedy
from pos_stream import CONTROLS, digest
from stream_certificate import SCENARIOS, require
from writer_replay import parse as writers

PRIMARY = "two1"
BASE = "size0"


def receipt(path):
    if path.suffix == ".gz":
        with gzip.open(path, "rb") as stream:
            raw = stream.read((128 << 10)+1)
        require(len(raw) <= 128 << 10, "oversized released receipt")
        return json.loads(raw)
    return json.loads(path.read_bytes())


def cases(directory, graph):
    path = directory/(graph+".json")
    packed = directory/(graph+".json.gz")
    require(path.exists() != packed.exists(), "ambiguous or missing receipt")
    source = receipt(path if path.exists() else packed)
    require(source["version"] == VERSION and source["graph"] == graph
            and source["input_bytes"] == ((source["rows"]+255)//256)*8, "wrong release group")
    inline = graph not in CONTROLS
    cases = parse(source["raw"], source["rows"], inline)
    if graph in REGIMES:
        trace = generate(graph)
        require(source["scope"] == "holdout" and source["rows"] == 256*len(trace.sizes)
                and digest(encode(trace)) == source["input_sha256"], "held-out input changed")
        yield "holdout", graph, trace, cases["inline"]
        return
    previous_bytes = (RESULTS/"vldb-pos-forecast-v1"/(graph+".json")).read_bytes()
    old = json.loads(previous_bytes)
    require(all(source[k] == old[k] for k in ("rows", "input_sha256", "input_bytes")),
            "changed forecast input")
    proof = json.loads((RESULTS/"vldb-pos-departure-v1"/(graph+".json")).read_bytes())
    require(proof["prior_sha256"] == digest(previous_bytes), "changed lower bound input")
    bounds = departures(proof["raw"], old)
    prior = writers(old["raw"], old["rows"])
    if graph != STRESS:
        journal = RESULTS/"vldb-pos-journal-v1"/graph/"receipt.json"
        frames = original(graph, json.loads(journal.read_bytes())["snapshot"])[0]
    for name, plans in cases.items():
        row, previous = plans[BASE], prior[name]
        lower = max(previous["bound"]["lower"], *(v["lower"] for v in bounds[name].values()))
        require(all(p["runs"] >= lower for p in plans.values()), "fewer runs than certified")
        for key, old_name in {"runs": "runs", "direct": "direct", "pressure": "pressure",
                              "oversized": "oversized", "inserted": "inserted", "grants": "granted",
                              "peak": "peak_pages", "active": "peak_active"}.items():
            require(row[key] == previous["pool"][old_name], "different baseline schedule")
        for key, value in previous["vectors"]["dyadic"].items():
            require(row[key] == value, "different dyadic baseline")
        if graph == STRESS:
            require(source["scope"] == "stress", "misidentified scale test")
            yield "stress", graph, None, plans
        else:
            require(source["scope"] == "journal", "misidentified physical control")
            chosen = set() if name == "inline" else greedy(frames, *SCENARIOS[name])
            trace = Trace(tuple(f.physical for f in frames),
                          tuple(ENTRY+(22 if i in chosen else f.local) for i, f in enumerate(frames)))
            stage = "measured" if name in PHYSICAL else "extra"
            if not previous["scalar"]["accepted"]:
                stage = "veto"
            yield stage, graph+"/"+name, trace, plans


def verify(plans, trace):
    for key, row in plans.items():
        if trace is not None:
            expected = simulate(trace, key[:-1], int(key[-1]))
            require(row == expected, f"policy mismatch {key} for {trace.sizes[:3]}")


def check(directory, replay=True):
    totals = defaultdict(lambda: defaultdict(Counter))
    individual = {}
    for graph in (*CONTROLS, *REGIMES, STRESS):
        for stage, label, trace, plans in cases(directory, graph):
            if replay:
                verify(plans, trace)
            original = plans[BASE]
            individual[label] = {k: plans[PRIMARY][k]-original[k]
                                 for k in ("runs", "calls", "inserted", "inspected")}
            for mode, row in plans.items():
                result = totals[stage][mode]
                result.update({k: v for k, v in row.items() if k not in ("peak", "active", "longest")})
                for key in ("peak", "active", "longest"):
                    result[key] = max(result[key], row[key])
                for key in ("calls", "inserted"):
                    result[key+"_wins"] += int(row[key] < original[key])
                    result[key+"_losses"] += int(row[key] > original[key])
                result["strictly_better_both"] += int(row["calls"] < original["calls"]
                                                       and row["inserted"] < original["inserted"])
                result["cases"] += 1
    counts = {key: row[BASE]["cases"] for key, row in totals.items()}
    require(counts == dict(measured=21, extra=12, veto=9, holdout=4, stress=1), "incomplete panels")
    return dict(totals=totals, primary_deltas=individual)


if __name__ == "__main__":
    runner = argparse.ArgumentParser(description=__doc__)
    runner.add_argument("directory", type=Path)
    output = runner.add_mutually_exclusive_group(required=True)
    output.add_argument("--record", type=Path)
    output.add_argument("--verify", type=Path)
    args = runner.parse_args()
    results = check(args.directory)
    if args.record:
        with args.record.open("x") as out:
            json.dump(results, out, indent=2)
    else:
        require(results == receipt(args.verify), "changed admission results")
    for group, totals in results["totals"].items():
        print(group, *(totals[k]["calls"] for k in (BASE, PRIMARY)))
