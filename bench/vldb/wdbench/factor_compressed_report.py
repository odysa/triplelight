"""Replay complete scalar receipts and isolate the cost of each mandatory root source."""

import argparse
from collections import Counter, defaultdict
from dataclasses import asdict
import gzip
import json
from pathlib import Path
import re
from statistics import median_low

from audit_pack import sha, uint
from factor_compressed import controls
from factor_compressed_cases import ARMS, POLICIES, WITH_DEFER, WITH_DIRECT, cases, graph, schedule
from factor_compressed_check import compare, direct_width, reference, storage
from factor_panel import LOADER, expected_document
from factor_race import REQUESTS, SIZES
from factor_race_report import COUNTERS, metrics, overhead, paired
from factor_scope import digest, require
from run import unique_object

METRICS = ("cpu_ns", "elapsed_ns", "index_bytes", "index_reads", "dictionary_bytes")
PHYSICAL = ("build", "hit", "admitted", "declined", "built_bytes", "mask_rows", "lane_rows",
            "decoded_rows", "payload_bytes", "donor_bytes", "donor_decoded_rows", "matched_rows",
            "frame_rows", "frames", "direct_frames", "intersections")


def medians(observed, starts):
    require(len(observed) == starts)
    keys = {key for item in observed for key in item}
    return {k: median_low([v.get(k, 0) for v in observed]) for k in keys}


def policies(mode, arm, costs):
    """Pair each measured policy with the scalar baseline and the cheaper forced policy."""
    scalar = f"{mode}/scalar"
    cursor, packed = f"{mode}/cursor", f"{mode}/packed"
    values = [dict(row, better=min(row[cursor], row[packed])) for row in costs.values()]
    return dict(vs_scalar=paired(values, arm, scalar), vs_forced=paired(values, arm, "better"))


def summary(panel, phase, arms):
    orders = tuple(dict.fromkeys(arm.split("/")[0] for arm in arms))
    names = {name for name, item in panel.items() if item["eligible"]}
    plain = {name: item[phase]["plain"] for name, item in panel.items() if name in names}
    traced = {name: item[phase]["traced"] for name, item in panel.items() if name in names}
    result = dict(cases=len(names), tracing={metric: overhead(plain, traced, metric, arms)
                                            for metric in METRICS[:2]}, work={}, comparisons={})
    for arm in arms:
        total = Counter()
        for name in names:
            data = panel[name]
            calls = data[phase]["logical"]["probes"][arm]
            total["scalar_probes"] += calls
            for metric, value in traced[name][arm].items():
                if metric in PHYSICAL:
                    total[metric] += value
            for metric in METRICS:
                source = plain if metric in METRICS[:2] else traced
                total[metric] += source[name][arm][metric]
        result["work"][arm] = total
    for metric in METRICS:
        source = plain if metric in METRICS[:2] else traced
        values = {name: {arm: data[arm][metric] for arm in arms} for name, data in source.items()}
        result["comparisons"][metric] = {
            f"{mode}/{policy}": policies(mode, f"{mode}/{policy}", values)
            for mode in orders for policy in POLICIES if policy != "scalar"}
    return result


def inspect_case(item, text, plans, samples, arms):
    roots = reference(item, text)
    width = direct_width(item) if arms != ARMS else None
    output = dict(reference=asdict(roots), eligible=roots.eligible())
    for phase in REQUESTS:
        traces = {arm: plans[item.name, phase, arm][0] for arm in arms}
        work = compare(traces, roots, width, arms == WITH_DEFER)
        stage = dict(logical=work, plain={}, traced={})
        for arm in arms:
            _, policy = arm.split("/")
            records = plans[item.name, phase, arm]
            require(len(records) == len(arms))
            calls = samples[item.name, phase, arm, True]
            for logical, values in zip(records, calls, strict=True):
                require(logical["logical"] == traces[arm]["logical"])
                require(logical["choices"] == traces[arm]["choices"])
                physical = storage(logical["storage"], work["status"][policy], roots)
                require(not (set(physical) & set(values)))
                values.update(physical)
            stage["plain"][arm] = medians(samples[item.name, phase, arm, False], len(arms))
            stage["traced"][arm] = medians(calls, len(arms))
        output[phase] = stage
    return output


def check_panel(lines, size, arms):
    info = next(lines)
    text = b"".join(graph(size))
    source = info["source"]
    require(source["loader"]["revision"] == LOADER and sha(source["loader"]["sha256"]))
    require(info["size"] == size and source["graph"] == digest(text) and source["triples"] == text.count(b"\n"))
    files = source["files"]
    require(set(files) == {"MANIFEST", "dictionary.unified", "spo", "pso", "pos", "osp"})
    require(all(sha(f["sha256"]) and uint(f["bytes"], 1) for f in files.values()))
    samples, plans = defaultdict(list), defaultdict(list)
    bodies, pings = {}, []
    failures, outcomes, io = Counter(), Counter(), Counter()
    processes = 0
    for ident, item in schedule(size, arms):
        trial = next(lines)
        processes += 1
        require(all(trial[k] == v for k, v in ident.items()))
        require(trial["query"] == digest(item.query()) and trial["count"] == item.count)
        if "ping" in trial:
            require(all(uint(trial["ping"][k]) for k in COUNTERS))
            pings.append(trial["ping"]["cpu_ns"])
        if "failure" in trial or trial.get("exit") != 0:
            failures[trial.get("failure", "exit")] += 1
        arm, traced = ident["route"], ident["traced"]
        for phase, row in zip(REQUESTS, trial["attempts"], strict=True):
            require(row["phase"] == phase)
            outcomes[row["status"]] += 1
            if row["status"] != "ok":
                continue
            require(row["typed"] == digest(json.dumps(expected_document(item.count), sort_keys=True).encode()))
            require(sha(row["body"]) and bodies.setdefault(item.name, row["body"]) == row["body"])
            require(bool(row["plan"]) == traced)
            if traced:
                plans[item.name, phase, arm].append(row["plan"])
            samples[item.name, phase, arm, traced].append(metrics(row, traced))
            io.update(queries=1, disk_bytes=row["disk_bytes"], pageins=row["pageins"],
                      read_intervals=int(row["disk_bytes"] > 0), fault_intervals=int(row["pageins"] > 0))
    report = dict(inputs=source, outcomes=outcomes, processes=processes, all_successful_io=io,
                  ping_count=len(pings), median_ping_cpu_ns=median_low(pings) if pings else None)
    if failures or any(key != "ok" for key in outcomes):
        return dict(report, failures=failures, incomplete=True)
    require(len(pings) == processes)
    results = {item.name: inspect_case(item, text, plans, samples, arms) for item in cases(size, arms)}
    decisions = {}
    for phase in REQUESTS:
        decisions[phase] = {policy: Counter(item[phase]["logical"]["status"][policy]
                                            for item in results.values()) for policy in POLICIES}
    return dict(report, cases=results, selections=decisions,
                summary={phase: summary(results, phase, arms) for phase in REQUESTS})


def reduce(path, arms=ARMS):
    require(arms in (ARMS, WITH_DIRECT, WITH_DEFER))
    with gzip.open(path) as raw:
        lines = (json.loads(line, object_pairs_hook=unique_object) for line in raw)
        header = next(lines)
        require(header["system"] == "Darwin" and sha(header["worker"]["sha256"]))
        require(re.fullmatch(r"[a-f0-9]{40}", header["worker"]["revision"]))
        require(len(header["timebase"]) == 2 and all(uint(n, 1) for n in header["timebase"]))
        panels = {str(size): check_panel(lines, size, arms) for size in SIZES}
        require(next(lines) == {"complete": True} and next(lines, None) is None)
        return dict(order=list(arms), source=digest(path.read_bytes()), host=header, panels=panels)


def compact(report):
    """Keep every case with a common arm order. Per-request counters stay in the archive."""
    for panel in report["panels"].values():
        for case in panel.get("cases", {}).values():
            for phase in REQUESTS:
                stage = case[phase]
                arms = {part: stage.pop(part) for part in ("plain", "traced")}
                for metric in METRICS:
                    part = "plain" if metric in METRICS[:2] else "traced"
                    stage[metric] = [arms[part][arm][metric] for arm in report["order"]]
                stage["probes"] = [stage["logical"]["probes"][arm] for arm in report["order"]]
                del stage["logical"]["probes"]
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--full", action="store_true")
    controls(parser)
    args = parser.parse_args()
    report = reduce(args.archive, args.arms)
    with args.output.open("x") as out:
        json.dump(report if args.full else compact(report), out, indent=2, sort_keys=True)
        out.write("\n")
