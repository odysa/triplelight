"""Summaries for the two frozen operation packets. Each comparison pairs
identical requests within one trial and timed pass. Speedup is control/arm.
The full denominator is retained even for a killed or incorrect packet.
"""

from collections import Counter, defaultdict
import csv
from itertools import combinations
import json

import comparisons
import hot_slots
from panel import SLOTS
from receipts import posting

HOT = set(map(str, SLOTS))
PROCESSES = (
    "wall_ns",
    "max_rss_bytes",
    "user_s",
    "system_s",
    "minor_faults",
    "major_faults",
    "in_blocks",
    "out_blocks",
    "temporary_peak_sampled_bytes",
    "temporary_samples",
)
OUTCOMES = ("completed", "wrong", "blocked", "timeout", "oom", "error")


def process(key, phase, raw, limit):
    use = raw.get("resources", {})
    head = (raw.get("log") or [{}])[0]
    return dict(
        key,
        phase=phase,
        limit_s=limit,
        process_status=use.get("status", "blocked"),
        exit_code=use.get("exit_code"),
        open_ns=head.get("open_ns"),
        **{k: use.get(k) for k in PROCESSES},
    )


def annotate(key, packet, raw, verdicts):
    first = {}
    gold = packet["gold"]
    for i, query in enumerate(packet["queries"]):
        first.setdefault(json.dumps(query, sort_keys=True), i)
    unique = set(first.values())
    for row in comparisons.events(key, packet, raw, verdicts):
        i = row["slot"] % len(gold)
        ref = gold[i]
        negative = "empty" if not ref["rows"] else "scalar_zero" if ref["scalar"] == "0" else "positive"
        yield dict(
            row,
            op=ref["op"],
            cohort=ref["cohort"],
            answer=negative,
            first_occurrence=i in unique,
            reverse_prefix=posting(packet["queries"][i]) is not None,
            expected_scalar=ref["scalar"],
            expected_fold=ref["fold"],
            expected_sha256=ref["sha256"],
        )


def groups(rows):
    result = defaultdict(list)
    for row in rows:
        result["all"].append(row)
        result["op/" + row["op"]].append(row)
        result[row["answer"]].append(row)
        if row["answer"] != "positive":
            result["negative"].append(row)
        if row["first_occurrence"]:
            result["unique"].append(row)
        if row["packet"] == "target":
            result["four" if row["label"] in HOT else "without_four"].append(row)
            result["reverse_prefix" if row["reverse_prefix"] else "other_operations"].append(row)
    return result


def totals(key, rows):
    counts = Counter(row["verdict"] for row in rows)
    complete = key["status"] == "ok" and counts["completed"] == len(rows)
    ns = sorted(r["ns"] for r in rows if r["ns"] is not None)
    sums = comparisons.totals(rows)
    return dict(
        key,
        planned=len(rows),
        **{k: counts[k] for k in OUTCOMES},
        observed_ns=sum(ns) if ns else None,
        **{k: v if complete or k == "unresolved" else None for k, v in sums.items()},
        **{f"p{p}_ns": ns[(p * len(ns) + 99) // 100 - 1] if complete else None for p in (50, 95, 99)},
    )


def compare(key, arm, control):
    pairs = []
    for a, b in zip(arm, control, strict=True):
        if a["label"] != b["label"]:
            raise ValueError("unpaired slot")
        usable = all(item["status"] == "ok" and item["verdict"] == "completed" for item in (a, b))
        if not usable:
            result = "unavailable"
        elif a["clock_unresolved"] or b["clock_unresolved"]:
            result = "unresolved"
        else:
            result = "slower" if a["ns"] > b["ns"] else "faster" if a["ns"] < b["ns"] else "tied"
        resolved = usable and result != "unresolved"
        pairs.append(
            dict(
                key,
                label=a["label"],
                op=a["op"],
                cohort=a["cohort"],
                answer=a["answer"],
                result=result,
                arm_verdict=a["verdict"],
                control_verdict=b["verdict"],
                ns=a["ns"],
                control_ns=b["ns"],
                extra_ns=a["ns"] - b["ns"] if resolved else None,
                speedup=b["ns"] / a["ns"] if resolved else None,
                slowdown=a["ns"] / b["ns"] if resolved else None,
                read_bytes=a["read_bytes"],
                control_read_bytes=b["read_bytes"],
            )
        )
    return pairs


def paired_totals(key, pairs):
    counts = Counter(p["result"] for p in pairs)
    valid = [p for p in pairs if p["extra_ns"] is not None]
    slower = [p for p in valid if p["result"] == "slower"]
    over = [p for p in slower if 2 * p["ns"] > 3 * p["control_ns"]]
    worst = max(slower, key=lambda p: p["extra_ns"], default={})
    factor = max(slower, key=lambda p: p["slowdown"], default={})
    ns = sum(p["ns"] for p in valid)
    baseline = sum(p["control_ns"] for p in valid)
    return dict(
        key,
        planned=len(pairs),
        resolved=len(valid),
        resolved_over_1_5=len(over),
        resolved_over_1_5_and_100us=sum(p["extra_ns"] > 100_000 for p in over),
        all_within_1_5=not over if valid and len(valid) == len(pairs) else None,
        **{k: counts[k] for k in ("faster", "slower", "tied", "unresolved", "unavailable")},
        speedup=baseline / ns if len(valid) == len(pairs) else None,
        resolved_speedup=baseline / ns if valid else None,
        resolved_extra_ns=ns - baseline if valid else None,
        slower_extra_ns=sum(p["extra_ns"] for p in slower) if valid else None,
        worst_extra_ns=worst.get("extra_ns"),
        worst_extra_slot=worst.get("label"),
        max_slowdown=factor.get("slowdown"),
        max_slowdown_slot=factor.get("label"),
    )


def report(plan, checked, base, packet):
    tables = defaultdict(list)
    outcomes = defaultdict(Counter)
    timed = defaultdict(dict)
    details = []
    for start, size, phases in checked:
        arm = start["arm"]
        launch = dict(trial=start["trial"], position=start["slot"], arm=arm)
        key = dict(
            launch, status=phases["target"]["status"], scans_status=phases.get("scans", {}).get("status")
        )
        build = comparisons.construction(key, start, size, base, packet("target"), anchor=SLOTS[0])
        build["bytes_per_triple"] = size["total"] / build["input_rows"] if size else None
        tables["starts"].append(build)
        tables["processes"].append(
            process(dict(launch, packet="shared"), "build", start["build"], plan["seconds"])
        )
        for scope, item in phases.items():
            raw = start if scope == "target" else start["scans"]
            key = dict(launch, packet=scope)
            limit = plan["seconds"] if scope == "target" else plan["scan_seconds"]
            for phase in ("proof", "time"):
                tables["processes"].append(process(key, phase, raw.get(phase, {}), limit))
            key["status"] = item["status"]
            outcomes[scope][item["status"]] += 1
            events = list(annotate(key, packet(item["name"]), raw, item["verdicts"]))
            tables["events"].extend(events)
            if scope == "target":
                details.extend(hot_slots.explain(packet("target"), start, events))
            for window in ("proof", "first", "warm"):
                rows = [row for row in events if row["window"] == window]
                buckets = groups(rows)
                if window != "proof":
                    timed[scope, start["trial"], window][arm] = buckets
                for group, items in buckets.items():
                    tables["totals"].append(totals(dict(key, window=window, group=group), items))
    for (scope, trial, window), arms in timed.items():
        for control, arm in combinations(plan["arms"], 2):
            key = dict(
                packet=scope,
                trial=trial,
                window=window,
                arm=arm,
                control=control,
                status=arms[arm]["all"][0]["status"],
                control_status=arms[control]["all"][0]["status"],
            )
            for group, rows in arms[arm].items():
                pairs = compare(key, rows, arms[control][group])
                if group == "all":
                    tables["slots"].extend(pairs)
                tables["regressions"].append(paired_totals(dict(key, group=group), pairs))
    tables["hot_slots"] = list(hot_slots.compare(details))
    summary = dict(pilot=plan["trials"] == 1, outcomes=outcomes, coverage={})
    for scope in outcomes:
        for window in ("proof", "first", "warm"):
            rows = [r for r in tables["events"] if r["packet"] == scope and r["window"] == window]
            summary["coverage"][scope + "/" + window] = dict(
                planned=len(rows),
                verdicts=Counter(r["verdict"] for r in rows),
                clock_unresolved=sum(r["clock_unresolved"] for r in rows),
            )
    return dict(tables, summary=summary)


def write(directory, report):
    directory.mkdir()
    for name, rows in report.items():
        if name == "summary":
            (directory / "summary.json").write_text(json.dumps(rows, indent=2) + "\n")
            continue
        with (directory / (name + ".tsv")).open("x", newline="") as output:
            writer = csv.DictWriter(
                output, fieldnames=list(rows[0]), dialect="excel-tab", lineterminator="\n"
            )
            writer.writeheader()
            writer.writerows(rows)
