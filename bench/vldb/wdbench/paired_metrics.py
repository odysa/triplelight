#!/usr/bin/env python3
"""Compare same-boot WDBench run.py campaigns by frozen case identity and interface."""

import argparse
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from audit_pack import encoded, require, same, uint
from paired_runs import answer, dispatch_metrics, load
from prepare import FILES

DEADLINES = {"timeout", "client_timeout"}
REFUSALS = {"memory_limit", "oversized_rows", "oversized_bytes", "unsupported_bnode", "unsupported"}
QUANTILES = (50, 95, 99)


def outcome(row):
    if row is None:
        return "unattempted"
    if row["status"] == "ok":
        return {"match": "verified_match", "mismatch": "mismatch", "unverified": "no_reference"}[row["reference"]]
    return row["status"]


def funnel(label):
    if label in REFUSALS:
        return "unsupported"
    if label in DEADLINES:
        return "timeout"
    if label == "worker_oom":
        return "oom"
    if label in {"verified_match", "mismatch", "no_reference", "unattempted"}:
        return label
    return "error"


def quantiles(values):
    ordered = sorted(values)
    return {f"p{p}": ordered[(p * len(ordered) - 1) // 100] if ordered else None for p in QUANTILES}


def distribution(values):
    values = list(values)
    return dict(n=len(values), total=sum(values), **quantiles(values))


def rate(count, ns):
    return count * 1e9 / ns if ns else None


def clocks(rows):
    times = distribution(row[row["mode"] + "_ns"] for row in rows)
    count = sum(row["typed"][0] for row in rows)
    return dict(clock_ns=times, rows=count, queries_per_s=rate(len(rows), times["total"]),
                rows_per_s=rate(count, times["total"]))


def censoring(attempts, complete, protocol):
    """Sensitivity of wall quantiles if deadline cases had finished at or after the configured cutoff."""
    cutoffs = []
    summary = {}
    for reason in sorted(DEADLINES):
        deadline = protocol["timeout_s"] + (protocol["grace_s"] if reason == "client_timeout" else 0)
        wall = [row["wall_ns"] for row in attempts if row["status"] == reason]
        summary[reason] = distribution(wall)
        cutoffs.extend(min(round(deadline * 1e9), n) for n in wall)
    exact = sorted(row["wall_ns"] for row in complete)
    n = len(exact) + len(cutoffs)
    upper = {}
    for p in QUANTILES:
        index = (n * p - 1) // 100
        upper[f"p{p}"] = exact[index] if 0 <= index < len(exact) else None
    return dict(censored=len(cutoffs), typed=len(exact), other_attempts=len(attempts) - n,
                observed_wall_ns=summary, lower_wall_ns=quantiles(exact + cutoffs), upper_wall_ns=upper)


def completion_bounds(selected, protocol):
    """Sensitivity over all selected cases, capped at the common request horizon."""
    horizon = round((protocol["timeout_s"] + protocol["grace_s"]) * 1e9)
    lower, upper, unknown = [], [], Counter()
    for row in selected:
        label = outcome(row)
        if label == "verified_match":
            low = high = min(row["wall_ns"], horizon)
        else:
            high = horizon
            if label in DEADLINES:
                cutoff = horizon if label == "client_timeout" else round(protocol["timeout_s"] * 1e9)
                low = min(cutoff, row["wall_ns"])
            else:
                low = 0
                unknown[label] += 1
        lower.append(low)
        upper.append(high)
    return dict(horizon_ns=horizon, unknown=unknown, lower_wall_ns=distribution(lower),
                upper_wall_ns=distribution(upper))


def memory(run):
    if run.protocol["cgroup_v2"] is None:
        return None
    after = [row["cgroup"] for row in run.samples.values() if row]
    workers = [leaf["final"] for leaf in run.segments]
    peaks = [row["peak_bytes"] for row in workers]
    require(all(uint(n) for n in peaks), "worker peaks")
    gauges = {}
    for key in ("current_bytes", "anon_bytes", "file_bytes"):
        values = [r[key] for r in after]
        require(all(uint(n) for n in values), "memory gauge")
        gauges[key] = dict(n=len(values), max=max(values, default=None), **quantiles(values))
    counters = {}
    for key in ("max_events", "oom", "oom_kill", "pgmajfault", "read_bytes"):
        values = [r[key] for r in workers if r[key] is not None]
        require(all(uint(n) for n in values), "worker counters")
        counters[key] = dict(observed=len(values), total=sum(values) if values else None)
    return dict(max_worker_peak_bytes=max(peaks, default=None), segments=len(workers),
                stops=Counter(s["reason"] for s in run.segments), after_request=gauges, lifetime=counters)


def summary(run, keys):
    selected = [run.samples[k] for k in keys]
    attempts = [row for row in selected if row]
    typed = [r for r in attempts if r["status"] == "ok"]
    verified = [r for r in typed if r["reference"] == "match"]
    labels = Counter(map(outcome, selected))
    wall = distribution(row["wall_ns"] for row in attempts)
    return dict(selected=len(keys), attempted=len(attempts), unattempted=labels["unattempted"],
                complete=len(typed), failed_attempts=len(attempts) - len(typed),
                outcomes=labels, funnel=Counter(funnel(outcome(r)) for r in selected),
                correct=len(verified), typed=clocks(typed), verified=clocks(verified),
                all_attempt_wall_ns=wall, attempted_per_wall_s=rate(len(attempts), wall["total"]),
                typed_per_wall_s=rate(len(typed), wall["total"]), correct_per_wall_s=rate(len(verified), wall["total"]),
                censoring=censoring(attempts, typed, run.protocol),
                capped_verified_sensitivity=completion_bounds(selected, run.protocol))


def intersection(left, right, keys):
    a, b = [[run.samples[k] for k in keys] for run in (left, right)]
    result = dict(n=len(keys), left=clocks(a), right=clocks(b))
    if left.mode == right.mode:
        field = left.mode + "_ns"
        ratios = [x[field] / y[field] for x, y in zip(a, b)]
        total = result["right"]["clock_ns"]["total"]
        result["left_over_right"] = dict(
            total_ratio=result["left"]["clock_ns"]["total"] / total if total else None,
            right_faster=sum(v > 1 for v in ratios), ties=ratios.count(1),
            left_faster=sum(v < 1 for v in ratios), **quantiles(ratios),
        )
        # Retain all large regressions, including short requests hidden by
        # summed clocks. Avoid making a threshold decision on rounded ratios.
        result["right_over_1_5x"] = [
            [key, x[field], y[field]] for key, x, y in zip(keys, a, b)
            if 2 * y[field] > 3 * x[field]
        ]
    return result


def match_tail(run, verified, changed):
    """Include all ties at each native-clock cutoff. Changed cases are verified on this side."""
    field = run.mode + "_ns"
    times = {k: run.samples[k][field] for k in verified}
    thresholds = quantiles(times.values())
    tails = {}
    for percentile in ("p95", "p99"):
        cutoff = thresholds[percentile]
        keys = {k for k, ns in times.items() if ns >= cutoff}
        tails[percentile] = dict(cutoff_ns=cutoff, verified=len(keys), changed=len(keys.intersection(changed)))
    return dict(changed_clock_ns=distribution(times[k] for k in changed), **tails)


def match_changes(left, right, keys, timed):
    a = {k for k in keys if outcome(left.samples[k]) == "verified_match"}
    b = {k for k in keys if outcome(right.samples[k]) == "verified_match"}
    lost = [k for k in keys if k in a and k not in b]
    gained = [k for k in keys if k in b and k not in a]
    result = dict(left_verified=len(a), right_verified=len(b), retained=len(a & b), neither=len(keys) - len(a | b),
                  lost=len(lost), gained=len(gained), net=len(gained) - len(lost), lost_ids=lost, gained_ids=gained,
                  lost_to=Counter(outcome(right.samples[k]) for k in lost),
                  gained_from=Counter(outcome(left.samples[k]) for k in gained))
    if timed:
        result.update(lost_tail=match_tail(left, a, lost), gained_tail=match_tail(right, b, gained))
    return result


def comparison(left, right, keys, *, timed=True):
    outcomes, stages = defaultdict(Counter), defaultdict(Counter)
    agreements, verified, differences = [], [], []
    for key in keys:
        a, b = left.samples[key], right.samples[key]
        x, y = outcome(a), outcome(b)
        outcomes[x][y] += 1
        stages[funnel(x)][funnel(y)] += 1
        if a and b and a["status"] == b["status"] == "ok":
            # A shared reference cannot be missing on just one complete
            # side or assign different verdicts to the same typed bag.
            equal = answer(a) == answer(b)
            require((x == "no_reference") == (y == "no_reference")
                    and (x == y if equal else not (x == y == "verified_match")), "conflicting reference labels")
            if not equal:
                differences.append(key)
            else:
                agreements.append(key)
                if x == y == "verified_match":
                    verified.append(key)
    result = dict(selected=len(keys), transitions=outcomes, funnel_transitions=stages, typed_disagreements=differences,
                  matches=match_changes(left, right, keys, timed))
    if timed:
        result.update(equal_typed=intersection(left, right, agreements), equal_verified=intersection(left, right, verified))
    return result


def analyze(paths, diagnostics=()):
    roots = set()
    batches = []
    for arm, root in paths:
        path = Path(root).resolve()
        require(path not in roots, "same run supplied twice")
        roots.add(path)
        batches.append((arm, load(root)))
    return summarize(batches, diagnostics)


def summarize(batches, diagnostics=()):
    """Summarize validated runs. Each batch contains one arm and its worker modes."""
    runs = {}
    protocol = None
    policies = {}
    for arm, batch in batches:
        require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", arm), "invalid arm name")
        for run in batch:
            protocol = protocol or run.protocol
            require(same(protocol, run.protocol), "different boot, suite, store, reference or resource controls")
            if runs:
                require(list(run.samples) == list(next(iter(runs.values())).samples), "different case order")
            name = f"{arm}/{run.mode}"
            require(name not in runs, "duplicate worker mode for arm")
            current = run.inputs["strategy"]
            prior = policies.setdefault(arm, current)
            require(prior.get("crj_anchor") == current.get("crj_anchor"), "anchor policies differ within an arm")
            require(prior.get("physical") == current.get("physical"), "physical controls differ within an arm")
            require(prior == current, "CRJ controls differ within an arm")
            runs[name] = run
    require(len(runs) >= 2, "provide two arms or both interfaces")
    keys = list(next(iter(runs.values())).samples)
    groups = {"all": keys, **{family: [k for k in keys if k.startswith(family + "/")] for family in FILES}}
    summaries = {}
    for name, run in runs.items():
        summaries[name] = dict(inputs=run.inputs, memory=memory(run),
                               groups={group: summary(run, members) for group, members in groups.items()})
    for arm, root in diagnostics:
        diagnostic, = load(root, diagnostic=True)
        name = f"{arm}/{diagnostic.mode}"
        require(name in runs and "diagnostic" not in summaries[name], "unknown or repeated diagnostic arm")
        current = diagnostic.inputs["strategy"]
        require(current.get("crj_anchor") == policies[arm].get("crj_anchor"), "diagnostic anchor differs")
        require(current.get("physical") == policies[arm].get("physical"), "diagnostic physical controls differ")
        require(current == policies[arm], "diagnostic CRJ controls differ")
        require(same(protocol, diagnostic.protocol)
                and diagnostic.inputs["worker_sha256"] == runs[name].inputs["worker_sha256"],
                "different diagnostic worker or protocol")
        summaries[name]["diagnostic"] = dict(
            inputs=diagnostic.inputs, crj=dispatch_metrics(diagnostic.dispatch),
            outcomes=Counter(map(outcome, diagnostic.samples.values())),
            comparison_from_timed=comparison(runs[name], diagnostic, keys, timed=False),
        )
    pairs = []
    # Folder order can be A/http, P/ids, P/http, A/ids. Preserve the
    # first-seen arm order across interfaces and pair HTTP before IDs.
    names = [f"{arm}/{mode}" for arm in policies for mode in ("http", "ids") if f"{arm}/{mode}" in runs]
    for left, right in combinations(names, 2):
        a, b = runs[left], runs[right]
        if a.mode == b.mode or left.split("/")[0] == right.split("/")[0]:
            changes = {k: [a.inputs["strategy"].get(k), b.inputs["strategy"].get(k)]
                       for k in sorted(a.inputs["strategy"].keys() | b.inputs["strategy"].keys())
                       if a.inputs["strategy"].get(k) != b.inputs["strategy"].get(k)}
            pairs.append(dict(left=left, right=right, control_changes=changes,
                              same_worker_binary=a.inputs["worker_sha256"] == b.inputs["worker_sha256"],
                              groups={label: comparison(a, b, members) for label, members in groups.items()}))
    require(pairs, "no comparable pairs")
    return dict(format="wdbench-paired-metrics-v1", protocol=protocol, runs=summaries, pairs=pairs)


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("output", type=Path, help="new JSON file")
    cli.add_argument("--run", action="append", nargs=2, required=True, metavar=("ARM", "DIRECTORY"))
    cli.add_argument("--dispatch", action="append", nargs=2, default=[], metavar=("ARM", "DIRECTORY"),
                     help="separate --dispatch-log campaign with the same worker")
    args = cli.parse_args(argv)
    try:
        result = analyze(args.run, args.dispatch)
        with args.output.open("xb") as handle:
            handle.write(encoded(result))
    except (ValueError, KeyError, TypeError, IndexError, AttributeError, OverflowError, RecursionError, OSError) as error:
        cli.error(str(error))


if __name__ == "__main__":
    main()
