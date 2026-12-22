#!/usr/bin/env python3
"""Compare complete WD result-interface jobs, retaining one slot per attempted query."""
import argparse
from collections import Counter, defaultdict
from itertools import combinations, product
import math
from pathlib import Path
from statistics import median

from audit_pack import encoded, require
from owned_audit import load
import owned_lexical as lex
import owned_releases as releases
from owned_protocol import ARMS, BINARY, CACHE
from prepare import digest


def quantiles(values):
    """Nearest rank. Missing observations stay distinct from zero."""
    v = sorted(values)
    return {f"p{p}": v[(len(v) * p + 99) // 100 - 1] for p in (50, 95, 99)} if v else None


def stats(rows, clock):
    ok = [r for r in rows if r["status"] == "ok"]
    wall = sum(r["wall_ns"] for r in rows)
    matched = sum(r["reference"] == "match" for r in ok)
    cgroups = [r["cgroup"] for r in rows]
    counters = {}
    for key in ("cpu_usec", "read_bytes", "write_bytes", "pgmajfault", "max_events", "oom", "oom_kill"):
        seen = [m[key + "_delta"] for m in cgroups if m[key + "_delta"] is not None]
        counters[key] = dict(observed=sum(seen) if seen else None, missing=len(rows) - len(seen))
    starts = [r["startup_ns"] for r in rows if "startup_ns" in r]
    sources = ("hdt", "jena") + (("hdt_tail",) if any("hdt_tail" in r["origins"] for r in rows) else ())
    return dict(
        attempts=len(rows), statuses=Counter(r["status"] for r in rows),
        comparisons=Counter(r["reference"] for r in rows), completed=len(ok),
        coverage={src: sum(src in r["origins"] for r in ok if r["reference"] == "match")
                  for src in sources},
        startup_ns=dict(count=len(starts), total=sum(starts), quantiles=quantiles(starts)),
        complete_clock_ns=quantiles(r[clock] for r in ok),
        complete_wall_ns=quantiles(r["wall_ns"] for r in ok),
        complete_outside_clock_ns=quantiles(r["wall_ns"] - r[clock] for r in ok),
        assigned_wall_ns=wall, attempts_per_exchange_s=len(rows) * 1e9 / wall,
        completed_per_exchange_s=len(ok) * 1e9 / wall, matches_per_exchange_s=matched * 1e9 / wall,
        max_cgroup_peak_bytes=max(m["peak_bytes"] for m in cgroups),
        max_process_hwm_bytes=max((m["hwm_bytes"] for m in cgroups if m["hwm_bytes"] is not None), default=None),
        process_missing=sum(m["hwm_bytes"] is None for m in cgroups), counters=counters,
    )


def cache_state(job, row):
    if job["manifest"]["suite"] not in CACHE:
        return "uncontrolled"
    if job["workers"][row["index"]]["residency"][-1]:
        return "residual"
    if not row["repeat"]:
        return "evicted"
    first = job["samples"][2 * row["index"]]
    if first["status"] != "ok" or first["start"] != row["start"]:
        return "unpaired"
    if row["cgroup"]["read_bytes_delta"] == row["cgroup"]["pgmajfault_delta"] == 0:
        return "repeat_no_reads"
    return "repeat_other"


def locality(job):
    """Compare only complete, equal first and repeat calls after verified prelaunch eviction."""
    m = job["manifest"]
    if m["suite"] not in CACHE:
        return {}
    clock = m["mode"] + "_ns"
    arms = {a: dict(pairs=[], excluded={}) for a in ARMS}
    for index, arm in enumerate(m["schedule"]):
        first, second = job["samples"][2 * index:2 * index + 2]
        conditions = [cache_state(job, row) for row in (first, second)]
        if (conditions != ["evicted", "repeat_no_reads"] or first["reference"] != "match"
                or second["reference"] != "match" or first["typed"] != second["typed"]):
            arms[arm]["excluded"][str(index)] = conditions
            continue
        arms[arm]["pairs"].append(dict(index=index, first_ns=first[clock], repeat_ns=second[clock]))
    for arm in arms.values():
        arm["first_over_repeat"] = geometric([r["first_ns"] / r["repeat_ns"] for r in arm["pairs"]])
    return arms


def summarize(job):
    m, rows = job["manifest"], job["samples"]
    elapsed = job["complete"]["elapsed_ns"] / 1e9
    arms = defaultdict(list)
    states = defaultdict(list)
    for row in rows:
        arms[row["arm"]].append(row)
        if m["suite"] in CACHE:
            states[row["arm"] + "/" + cache_state(job, row)].append(row)
    lifetimes = [leaf for w in job["workers"] for leaf in w["cgroups"]]
    clock = m["mode"] + "_ns"
    return dict(started_ns=m["started_ns"], ended_ns=job["complete"]["ended_ns"],
                elapsed_ns=job["complete"]["elapsed_ns"], attempts_per_s=len(rows) / elapsed,
                completed_per_s=sum(r["status"] == "ok" for r in rows) / elapsed,
                matches_per_s=sum(r["reference"] == "match" for r in rows) / elapsed,
                launches=len(m["schedule"]), starts=len(lifetimes),
                max_lifetime_cgroup_bytes=max(leaf["final"]["peak_bytes"] for leaf in lifetimes),
                worker_ends=Counter(leaf["reason"] for leaf in lifetimes),
                arms={k: stats(v, clock) for k, v in arms.items()},
                cache={k: stats(v, clock) for k, v in states.items()}, locality=locality(job))


def common_slots(left, right):
    require(left.keys() == right.keys(), "unbalanced assignments")
    transitions = Counter()
    comparable = equal = 0
    mismatches = []
    for key, a in left.items():
        b = right[key]
        transitions[a["status"] + "->" + b["status"]] += 1
        if a["status"] == b["status"] == "ok":
            comparable += 1
            if a["typed"] == b["typed"]:
                equal += 1
            else:
                mismatches.append(list(key))
    return dict(paired=len(left), statuses=transitions, complete=comparable, equal=equal, mismatches=mismatches)


def geometric(values):
    return round(math.exp(math.fsum(map(math.log, values)) / len(values)), 8) if values else None


def paired(left, right, clock, inconsistent):
    """Only equal complete bags on every assigned launch contribute to clock ratios."""
    evidence = common_slots(left, right)
    grouped = defaultdict(lambda: defaultdict(lambda: [[], []]))
    excluded = defaultdict(list)
    for key, a in left.items():
        b = right[key]
        case, block, _ = key
        if (case in inconsistent or a["status"] != "ok" or b["status"] != "ok" or a["typed"] != b["typed"]
                or a["reference"] == "mismatch" or b["reference"] == "mismatch"):
            excluded[case].append(list(key[1:]))
            continue
        for sample, times in zip((a, b), grouped[case][block]):
            times.append(sample[clock])
    common = {k: v for k, v in grouped.items() if k not in excluded}
    ratios = {}
    details = {}
    for case, values in common.items():
        medians = [[median(arm) for arm in v] for v in values.values()]
        base, integrated = (median(v) for v in zip(*medians))
        ratios[case] = base / integrated
        details[case] = dict(base_ns=base, integrated_ns=integrated, ratio=round(ratios[case], 8))
    blocks = []
    if common:
        for index in next(iter(common.values())):
            times = [values[index] for values in common.values()]
            ratio = geometric([median(a) / median(b) for a, b in times])
            single = [geometric([a[i] / b[j] for a, b in times])
                      for i, j in product(range(len(times[0][0])), range(len(times[0][1])))]
            blocks.append(dict(index=index, ratio=ratio, single_launch=single))
    dropped = []
    if len(ratios) > 1:
        logs = {k: math.log(v) for k, v in ratios.items()}
        total = math.fsum(logs.values())
        dropped = [round(math.exp((total - x) / (len(logs) - 1)), 8) for x in logs.values()]
    return dict(**evidence, common_ids=len(common), excluded=dict(excluded),
                base_over_integrated=geometric(list(ratios.values())), by_id=details, blocks=blocks,
                omit_one_range=[min(dropped), max(dropped)] if dropped else None,
                slower=[k for k in ratios if ratios[k] < 1], faster=[k for k in ratios if ratios[k] > 1])


def analyze(jobs):
    pin = None
    workers, identities, summaries, inputs = {}, {}, {}, {}
    bags = defaultdict(set)
    arms = defaultdict(dict)
    issues = []
    warm = {}
    end = 0
    for job in sorted(jobs, key=lambda j: j["manifest"]["started_ns"]):
        m = job["manifest"]
        suite, policy, mode = m["suite"], m["policy"], m["mode"]
        tag = "/".join((suite, mode, policy))
        if m["format"] == releases.FORMAT:
            key = "panel"
            identity = {a: v["workers"][mode]["binary_sha256"] for a, v in m[key]["releases"].items()}
        else:
            key, identity = "revision", m["binary_sha256"]
        shared = {k: m[k] for k in (key, "driver", "boot_sha256", "kernel", "machine", "store", "graph")}
        pin = shared if pin is None else pin
        require(tag not in inputs and pin == shared and end <= m["started_ns"], "overlap, duplicate or pin drift")
        end = job["complete"]["ended_ns"]
        require(workers.setdefault(mode, identity) == identity, "worker changed")
        for key, value in m["query_sha256"].items():
            require(identities.setdefault(key, value) == value, "changed query identity")
        inputs[tag] = digest(encoded(job))
        summaries[tag] = summarize(job)
        if suite == lex.SUITE:
            warm[mode] = lex.repeat_eligibility(job["samples"])
        for row in job["samples"]:
            case, index, repeat = row["case"], row["index"], row["repeat"]
            if row["status"] == "ok":
                bags[case].add(tuple(row["typed"]))
            if row["status"] == "invalid_answer" or row["reference"] == "mismatch":
                issues.append([tag, index, case, repeat])
            # Pair neighboring control and treatment launches inside each mirror.
            key = (case, index // 4, (index % 4) // 2)
            cell = arms[suite, repeat, row["arm"], mode]
            require(key not in cell, "duplicate policy slot")
            cell[key] = row
    require(pin, "no completed jobs")
    inconsistent = {k for k in bags if len(bags[k]) > 1}
    modes, policies = {}, {}
    for suite, repeat in sorted({k[:2] for k in arms}):
        for arm in ARMS:
            for a, b in combinations(BINARY, 2):
                x, y = arms.get((suite, repeat, arm, a)), arms.get((suite, repeat, arm, b))
                if x and y:
                    modes[f"{suite}/{repeat}/{arm}/{a}/{b}"] = common_slots(x, y)
        for mode in BINARY:
            x, y = (arms.get((suite, repeat, arm, mode)) for arm in ARMS)
            if x and y:
                blocked = inconsistent.copy()
                if suite == lex.SUITE and repeat == 1:
                    blocked.update(warm[mode]["disqualified"])
                    strict = blocked.union(warm[mode]["reads_or_unknown"])
                    warm[mode]["observed_zero_reads"] = paired(x, y, mode + "_ns", strict)
                policies[f"{suite}/{repeat}/{mode}"] = paired(x, y, mode + "_ns", blocked)
    version = "wdbench-releases-report-v1" if "panel" in pin else "wdbench-results-report-v1"
    return dict(format=version, pin=pin, workers=workers, inputs_sha256=inputs,
                assigned_ids=len(identities), completed_ids=len(bags), jobs=summaries, policy_pairs=policies,
                interface_pairs=modes, failed_checks=issues, inconsistent_ids=sorted(inconsistent),
                **({"warm_followup": warm} if warm else {}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", type=Path, nargs="+")
    parser.add_argument("--verify", type=Path)
    args = parser.parse_args()
    report = analyze(load(path) for path in args.inputs)
    if args.verify:
        require(args.verify.read_bytes() == encoded(report), "report drift")
    else:
        print(encoded(report).decode(), end="")
    return int(bool(report["failed_checks"] or report["inconsistent_ids"]))


if __name__ == "__main__":
    raise SystemExit(main())
