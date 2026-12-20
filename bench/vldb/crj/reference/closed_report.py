#!/usr/bin/env python3
"""Audit a closed-count replay and report complete workers and successful requests separately."""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
import math
from pathlib import Path
from statistics import median


def require(valid, message):
    if not valid:
        raise ValueError(message)


def audit_trace(entry, arm, case):
    name = "closed-count" if arm in ("before", "count") else f"closed-{arm}-count"
    events = entry["events"]
    require(len(events) == 1, f"missing or repeated dispatch for {case['id']}")
    event = events[0]
    require(event["strategy"] == name and event["fallback"] is False,
            f"wrong strategy for {case['id']}")
    require(event["links"] == case["links"] and event["rows"] == 1 and event["prefixes"] == 0,
            f"unexpected projection for {case['id']}")
    require(event["multiplicity"] == case["expected_count"], f"wrong result for {case['id']}")


def summary(times):
    if not times:
        return {}
    values = sorted(times)
    return dict(n=len(values), median_ns=median(values),
                p95_ns=values[math.ceil(0.95 * len(values)) - 1],
                p99_ns=values[math.ceil(0.99 * len(values)) - 1])


def report(suite, path):
    raw = (suite / "manifest.json").read_bytes()
    manifest = json.loads(raw)
    with path.open() as stream:
        header = json.loads(next(stream))
        samples = [json.loads(line) for line in stream]
    cases = {c["id"]: c for c in manifest["cases"]}
    require(header["schema"] == "packed-scc-local-v1" and header["order"] == list(cases),
            "unknown schema or query order")
    require(header["workload"]["workload_sha256"] == hashlib.sha256(raw).hexdigest(),
            "different workload")
    arms, blocks = header["policies"], header["blocks"]
    expected = []
    for b in range(blocks):
        cut = b % len(arms)
        order = arms[cut:] + arms[:cut]
        expected.extend((b, a) for a in [*order, *reversed(order)])
    require([(s["block"], s["arm"]) for s in samples] == expected, "incomplete mirrored blocks")
    cpu, outcomes = defaultdict(list), defaultdict(Counter)
    attempts = defaultdict(lambda: defaultdict(Counter))
    latency = defaultdict(lambda: defaultdict(list))
    for worker in samples:
        arm = worker["arm"]
        cpu[arm].append(worker["user_ns"] + worker["system_ns"])
        failures = {(s["id"], s["repeat"]): s["status"] for s in worker["failures"]}
        require(len(failures) == len(worker["failures"]), "duplicate failure records")
        results = Counter()
        warmups, runs = header["warmups"], header["runs"]
        require(len(worker["latency_ns"]) == warmups + runs, "incomplete rounds")
        traces = iter(worker["traces"])
        for repeat, times in enumerate(worker["latency_ns"], -warmups):
            for case_id, elapsed in zip(cases, times, strict=True):
                status = failures.pop((case_id, repeat), "ok")
                results[status] += 1
                if header["diagnostics"]:
                    trace = next(traces, None)
                    require(trace and (trace["id"], trace["repeat"]) == (case_id, repeat),
                            "missing or misaligned trace")
                    if status == "ok":
                        audit_trace(trace, arm, cases[case_id])
                if repeat >= 0:
                    attempts[arm][case_id][status] += 1
                    if status == "ok":
                        require(isinstance(elapsed, int) and elapsed >= 0, "missing latency")
                        latency[arm][case_id].append(elapsed)
        require(not failures and results == worker["outcomes"], "inconsistent outcomes")
        require(next(traces, None) is None, "extra trace")
        outcomes[arm].update(results)
    return dict(
        mode=header["mode"], memory_mib=header["memory_mib"], diagnostics=header["diagnostics"],
        arms={a: dict(worker_cpu=summary(cpu[a]), all_attempts=outcomes[a],
                      measured={q: dict(attempts=attempts[a][q], **summary(latency[a][q]))
                                for q in cases}) for a in arms})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite", type=Path)
    parser.add_argument("samples", type=Path, nargs="+")
    args = parser.parse_args()
    for source in args.samples:
        print(json.dumps(dict(source=source.name, **report(args.suite, source))))
