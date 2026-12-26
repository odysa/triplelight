"""Account for construction and every scheduled answer, including blocked suffixes."""

from collections import Counter, defaultdict
from fractions import Fraction

import comparisons
import full_packet as full
import full_tables
import hot_slots
import next_production as prod
from panel import require
from receipts import encode

# Width of the consumer in query.rs, including both words of a scalar.
WIDTH = {
    "contains": 16, "scan": 24, "range": 24, "count": 16, "seek": 24,
    "forward": 8, "reverse": 8, "predicates": 8, "intersect": 8,
    "intersect_count": 16, "join": 16, "aggregate": 16,
}
ORDERS = ("SPO", "SOP", "PSO", "POS", "OSP", "OPS")


def scan_order(query):
    """operations.rs chooses the last order tying for longest bound prefix."""
    if "range" in query:
        return ORDERS[query["range"][0]]
    pattern = dict(zip("SPO", query["scan"], strict=True))

    def prefix(order):
        return next((i for i, column in enumerate(order) if pattern[column] is None), 3)

    return max(reversed(ORDERS), key=prefix)


def construction(key, start, size, phases):
    build = start["build"]
    header = build["log"][0] if size else {}
    wall = build["resources"]["wall_ns"]
    stages = ("load_ns", "build_ns", "persist_ns")
    complete = all(p["status"] == "ok" for p in phases.values())
    # Each packet's timing process includes opening once and both timed passes.
    timed = sum(raw["time"]["resources"]["wall_ns"] for raw in (start, start["scans"])) if complete else None
    return dict(
        key,
        start_ns=start["start_ns"], end_ns=start["end_ns"],
        build_status=build["resources"]["status"],
        target_status=phases["target"]["status"], scans_status=phases["scans"]["status"],
        worker_sha256=start["binary"]["sha256"], image_sha256=start.get("image", {}).get("sha256"),
        input_rows=header.get("input_rows"),
        grammar=encode(header["grammar"]).decode() if "grammar" in header else None,
        **{k: (size or {}).get(k) for k in ("payload", "navigation", "replicas", "framing", "total")},
        bytes_per_triple=size["total"] / header["input_rows"] if size else None,
        **{k: header.get(k) for k in stages},
        load_build_persist_ns=sum(header[k] for k in stages) if size else None,
        build_wall_ns=wall,
        build_plus_both_timed_processes_ns=wall + timed if complete else None,
    )


def events(key, packet, raw, verdicts):
    proof = raw.get("proof", {}).get("log", [])[1:]
    statuses = {}
    for phase, states in verdicts.items():
        status = raw.get(phase, {}).get("resources", {}).get("status", "blocked")
        statuses[phase] = "wrong" if status == "ok" and "wrong" in states else status
    for row in full_tables.annotate(key, packet, raw, verdicts):
        i = row["slot"] % len(packet["queries"])
        query = packet["queries"][i]
        evidence = row["window"] == "proof" and i < len(proof)
        width = WIDTH[row["op"]]
        cache = hot_slots.cache_delta(proof, i) if evidence and row["arm"] in prod.ADAPTERS else {}
        yield dict(
            row,
            status=statuses["proof" if row["window"] == "proof" else "time"],
            metered=row["read_bytes"] is not None if row["ns"] is not None else None,
            scan_order=scan_order(query) if row["op"] in ("range", "scan") else None,
            expected_output_bytes=width * row["expected_rows"],
            output_bytes=width * row["rows"] if row["rows"] is not None else None,
            proof_extra=encode(proof[i]["extra"]).decode() if evidence else None,
            **{k: cache.get(k) for k in hot_slots.CACHE},
        )


def groups(rows):
    buckets = full_tables.groups(rows)
    for row in rows:
        if row["packet"] == "scans":
            buckets["order/" + row["scan_order"]].append(row)
            broad = row["op"] == "range" or row["cohort"] == "mask-0"
            buckets["all_rows" if broad else "one_bound"].append(row)
    return buckets


def totals(key, rows):
    result = full_tables.totals(key, rows)
    flushed = [row for row in rows if row["ns"] is not None]
    result["expected_output_bytes"] = sum(row["expected_output_bytes"] for row in rows)
    for field in (*comparisons.WORK, "output_bytes"):
        known = flushed and all(row[field] is not None for row in flushed)
        result["observed_" + field] = sum(row[field] for row in flushed) if known else None
    result["output_bytes"] = result["observed_output_bytes"] if result["ns"] is not None else None
    return result


def exceeds(ns, baseline):
    return 2 * ns > 3 * baseline


def paired(key, arm, control):
    """A flushed pair in a partial stream is evidence only for that individual pair."""
    for row, base in zip(arm, control, strict=True):
        require(row["label"] == base["label"] and row["slot"] == base["slot"], "unpaired slot")
        if row["verdict"] != "completed" or base["verdict"] != "completed":
            state = "unavailable"
        elif row["clock_unresolved"] or base["clock_unresolved"]:
            state = "unresolved"
        else:
            state = "resolved"
        ns, baseline = row["ns"], base["ns"]
        yield dict(
            key, slot=row["slot"], label=row["label"], op=row["op"], cohort=row["cohort"],
            verdict=row["verdict"], control_verdict=base["verdict"], state=state,
            ns=ns, control_ns=baseline,
            extra_ns=ns - baseline if state == "resolved" else None,
            gt_1_5x=exceeds(ns, baseline) if state == "resolved" else None,
        )


def p99(values):
    values = sorted(values)
    return values[(99 * len(values) + 99) // 100 - 1]


def regressions(key, pairs):
    counts = Counter(p["state"] for p in pairs)
    valid = [p for p in pairs if p["state"] == "resolved"]
    violations = sum(p["gt_1_5x"] for p in valid)
    completed = key["status"] == key["control_status"] == "ok" and not counts["unavailable"]
    resolved = completed and not counts["unresolved"]
    # p99 of ratios and ratio of marginal p99s answer different questions.
    arm = p99(p["ns"] for p in pairs) if completed else None
    control = p99(p["control_ns"] for p in pairs) if completed else None
    ratios = (Fraction(p["ns"], p["control_ns"]) for p in valid)
    ratio = p99(ratios) if resolved else None
    return dict(
        key, planned=len(pairs), resolved=len(valid),
        unresolved=counts["unresolved"], unavailable=counts["unavailable"],
        observed_gt_1_5x=violations, gt_1_5x=violations if resolved else None,
        p99_ns=arm, control_p99_ns=control,
        p99_gt_1_5x=exceeds(arm, control) if arm and control else None,
        p99_paired_ratio=float(ratio) if resolved else None,
        p99_paired_ratio_gt_1_5x=ratio > Fraction(3, 2) if resolved else None,
    )


def process(key, phase, raw, limit):
    head = (raw.get("log") or [{}])[0]
    return dict(
        full_tables.process(key, phase, raw, limit),
        **{k: head.get(k) for k in ("resident_extra_bytes", "resident_bytes", "decoded_ns", "transpose_ns")},
    )


def report(plan, checked, digest):
    tables = defaultdict(list)
    timed = defaultdict(dict)
    outcomes = defaultdict(Counter)
    for start, size, phases in checked:
        launch = dict(trial=start["trial"], position=start["slot"], arm=start["arm"])
        tables["starts"].append(construction(launch, start, size, phases))
        tables["processes"].append(
            process(dict(launch, packet="shared"), "build", start["build"], plan["seconds"])
        )
        for scope, item in phases.items():
            raw = start if scope == "target" else start["scans"]
            key = dict(launch, packet=scope)
            limit = plan["seconds"] if scope == "target" else plan["scan_seconds"]
            for phase in ("proof", "time"):
                tables["processes"].append(process(key, phase, raw.get(phase, {}), limit))
            outcomes[scope][item["status"]] += 1
            rows = list(events(key, full.packet(item["name"]), raw, item["verdicts"]))
            tables["events"].extend(rows)
            for window in ("proof", "first", "warm"):
                buckets = groups([row for row in rows if row["window"] == window])
                if window != "proof":
                    timed[scope, start["trial"], window][start["arm"]] = buckets
                for name, sample in buckets.items():
                    fields = dict(key, window=window, group=name, status=sample[0]["status"])
                    tables["totals"].append(totals(fields, sample))
    for (scope, trial, window), arms in timed.items():
        contrasts = [("A", arm) for arm in plan["arms"][1:]]
        if prod.RESERVE in arms:
            contrasts.append((prod.ZERO, prod.RESERVE))
        for baseline, arm in contrasts:
            control = arms[baseline]
            key = dict(
                trial=trial, packet=scope, window=window, arm=arm, control=baseline,
                status=arms[arm]["all"][0]["status"], control_status=control["all"][0]["status"],
            )
            for group, rows in arms[arm].items():
                pairs = list(paired(key, rows, control[group]))
                if group == "all":
                    tables["slots"].extend(pairs)
                tables["regressions"].append(regressions(dict(key, group=group), pairs))
    summary = dict(
        plan_sha256=digest, pilot=plan["trials"] == 1, page_cache=plan["page_cache"],
        arms=plan["arms"], outcomes=outcomes, coverage={},
    )
    for scope in outcomes:
        for window in ("proof", "first", "warm"):
            rows = [r for r in tables["events"] if r["packet"] == scope and r["window"] == window]
            summary["coverage"][scope + "/" + window] = dict(
                planned=len(rows), verdicts=Counter(r["verdict"] for r in rows),
                clock_unresolved=sum(r["clock_unresolved"] for r in rows),
            )
    return dict(tables, summary=summary)
