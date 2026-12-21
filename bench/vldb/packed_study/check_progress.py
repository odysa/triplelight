#!/usr/bin/env python3
"""Replay only complete coverage campaigns. Retain every per-query control ratio."""
from collections import Counter, defaultdict
import json
from pathlib import Path
from statistics import median
import sys

from check_comparison import artifacts, check_builds, check_inputs, events, require, timings
from plan import LIMITS
from progress_plan import POLICIES, calls, diagnostics, schedule


def check_measurements(rows, expected, evict):
    groups, samples = defaultdict(list), defaultdict(list)
    first, observations = Counter(), 0
    for ordinal, tag in enumerate(schedule()):
        mode, arm, group = tag["mode"], tag["arm"], tag["group"]
        read = 0
        for number, (cycle, name) in enumerate(calls(group, LIMITS["runs"])):
            row = next(rows)
            require(all(row[k] == v for k, v in tag.items())
                    and (row["kind"], row["ordinal"], row["request"], row["cycle"], row["query"]) ==
                    ("query", ordinal, number, cycle, name), "schedule or direction changed")
            require(row["status"] == "ok" and row["start"] == 1 and row["typed"] == expected[name]
                    and row["bytes"] > 0, "bad answer or restart")
            if mode == "ids":
                require(row["id_rows"] == expected[name][0], "ID cardinality mismatch")
            key = "ids_ns" if mode == "ids" else "wall_ns"
            require(0 < row[key] <= row["wall_ns"] and row["startup_ns"] > 0, "bad clock")
            resource = (row["startup_ns"], row["resident_bytes"])
            if evict:
                require(row["resident_bytes"] >= 0 and row["read_bytes"] >= read and row["hwm_bytes"] > 0,
                        "missing Linux counters")
            else:
                require(row["resident_bytes"] is None, "uncontrolled cache labeled cold")
            if number == 0:
                worker = resource
                label = "uncontrolled" if not evict else "residual" if row["resident_bytes"] else "cold"
                first[label] += 1
            else:
                require(resource == worker, "worker changed during run")

            phase = "prologue" if cycle < 0 else "first_cycle" if cycle == 0 else "repeat"
            measured = dict(row, incremental_read_bytes=row.get("read_bytes", 0) - read)
            groups[mode, group, arm, phase].append(measured)
            if number == 0:
                groups[mode, group, arm, label].append(measured)
            samples[mode, group, arm, phase, name, tag["turn"]].append(row[key])
            read = row.get("read_bytes", 0)
            observations += 1

    summary, costs = {}, {}
    for (mode, group, arm, phase), seen in groups.items():
        latencies = timings(mode, seen)
        if not evict:
            latencies.pop("sum_read_bytes", None)
            latencies.pop("max_hwm_bytes", None)
        prefix = "/".join((mode, group, arm, phase))
        summary[prefix] = latencies
        if phase in ("cold", "residual", "uncontrolled"):
            continue
        for name in sorted({r["query"] for r in seen}):
            medians = [median(samples[mode, group, arm, phase, name, t]) for t in (0, 1)]
            ratios = {}
            for baseline in ("main", "off", "adaptive", "feedback", "carry", "progressive"):
                if baseline != arm:
                    ratios[baseline] = median(
                        medians[t] / median(samples[mode, group, baseline, phase, name, t]) for t in (0, 1))
            costs[prefix + "/" + name] = dict(median_ns=median(medians), paired_time_ratios=ratios)
    return dict(attempts=observations, completed=observations, first_requests=first, timings=summary,
                by_query=costs)


def logical(trace):
    # Full target postings can already be present. Compare the realized
    # shrinking schedule only when the same filtering operations dispatched.
    omitted = ("workspace.", "access.", "gap_mask.", "coverage.", "directory.", "frames.direct", "frames.replays", "frames.visits")
    aliases = {"filter.progressive": "filter.fence", "multi.progressive": "multi.feedback",
               "multi.adaptive": "multi.feedback"}
    return {aliases.get(k, k): value for k, value in trace.items()
            if value and not k.startswith(omitted)}


def without_directory(trace):
    return {k: v for k, v in trace.items() if not k.startswith("directory.")}


def check_traces(rows, expected):
    probes = {}
    totals = defaultdict(Counter)
    for group, arm in diagnostics():
        for cycle, query in calls(group, 1):
            row = next(rows)
            require((row["kind"], row["group"], row["arm"], row["cycle"], row["query"]) ==
                    ("trace", group, arm, cycle, query), "missing diagnostics")
            require(row["status"] == "ok" and row["typed"] == expected[query], "diagnostic mismatch")
            trace = events("\n".join(row["events"]).encode())
            require(arm in ("progressive", "gallop") or "coverage.targets" not in trace,
                    "progressive work in an unrelated arm")
            reported = sum(line.startswith("packed_progressive ") for line in row["events"])
            require(reported == trace["filter.progressive"] + trace["multi.progressive"],
                    "missing coverage report")
            probes[group, cycle, query, arm] = trace
            totals[f"{group}/{cycle}/{arm}"].update(trace)
    aligned, changed = [], []
    for (group, cycle, query, arm), trace in probes.items():
        if arm != "progressive":
            continue
        fast = probes[group, cycle, query, "gallop"]
        require(without_directory(fast) == without_directory(trace), "gallop changed rank demand")
        if not trace["coverage.targets"]:
            continue
        key = f"{group}/{cycle}/{query}"
        # A two-list adaptive probe can build a full target. Use fence
        # filtering there. Multi-list adaptive can already reuse complete
        # targets after a prologue, so keep that behavior fixed.
        control = "feedback" if trace["filter.progressive"] else "adaptive"
        baseline = probes[group, cycle, query, control]
        if logical(trace) != logical(baseline):
            changed.append(key)
            continue
        saved = baseline["frames.visits"] - trace["frames.visits"]
        direct = baseline["frames.direct"] - trace["frames.direct"]
        require(saved == trace["coverage.reused"] and 0 <= direct <= saved, "wrong saved reads")
        aligned.append(key)
    require(aligned and any(t["coverage.reused"] for t in totals.values()),
            "coverage reuse was never observed")
    return dict(probes=len(probes), aligned=aligned, changed_dispatch=changed, totals=totals)


def summarize(manifest, samples):
    require(manifest["version"] == "packed-coverage-v1" and manifest["frame_windows"] == 0
            and manifest["builds"] == ["main", "control"] and manifest["policies"] == POLICIES,
            "different coverage experiment")
    require(manifest["evict"] is False or (manifest["evict"] is True and manifest["system"] == "Linux"),
            "wrong cache protocol")
    expected = check_inputs(manifest)
    rows = iter(samples)
    try:
        builds, _ = check_builds(rows, manifest["builds"])
        measurements = check_measurements(rows, expected, manifest["evict"])
        trace = check_traces(rows, expected)
    except StopIteration as exc:
        raise ValueError("truncated coverage study") from exc
    require(next(rows, None) is None, "extra observation")
    return dict(commits=manifest["commits"], builds=builds, **measurements, diagnostics=trace)


def verify(root):
    data = artifacts(root, ("setup.json", "samples.jsonl"))
    return summarize(json.loads(data["setup.json"]), map(json.loads, data["samples.jsonl"].splitlines()))


if __name__ == "__main__":
    print(json.dumps(verify(Path(sys.argv[1])), indent=2, sort_keys=True))
