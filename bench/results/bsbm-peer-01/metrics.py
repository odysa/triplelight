"""Pair only whole qualifying labels. Resource and diagnostic denominators stay separate."""
from collections import Counter
from statistics import median
import design as d

PHASES = {
    "all": (0, 1, 2, 3, 4, 5),
    "first": (0,),
    "second": (1,),
    "warm": (2, 3, 4, 5),
    "pass_1": (0, 1, 2),
    "pass_2": (3, 4, 5),
}


def nearest(values, percentile):
    if not values:
        return None
    return sorted(values)[(len(values) * percentile + 99) // 100 - 1]


def paired(suite, sessions):
    accepted = set()
    pairs = []
    for key in d.ROWS[suite]:
        by_start = {}
        for run, calls, ready in sessions:
            group = [x for x in calls if x["label"] == key]
            d.equal([x["ordinal"] for x in group], list(range(6)), "repetition census")
            by_start[run["pair"], run["engine"]] = (group, ready)
        eligible = all(ready and all(c["status"] == d.GOOD for c in group)
                       for group, ready in by_start.values())
        if eligible:
            accepted.add(key)
        for trial in (1, 2):
            row = dict(suite=suite, label=key, ordered=int(key in d.ORDERED[suite]), pair=trial,
                       scheduled=12, strict_label=int(eligible))
            for engine, prefix in ((d.TL, "tl"), (d.OX, "ox")):
                group, _ = by_start[trial, engine]
                row[prefix + "_matches"] = sum(c["status"] == d.GOOD for c in group)
                row[prefix + "_first_ns"] = group[0]["elapsed_ns"] if eligible else None
                row[prefix + "_second_ns"] = group[1]["elapsed_ns"] if eligible else None
                row[prefix + "_warm_ns"] = median(c["elapsed_ns"] for c in group[2:]) if eligible else None
                row[prefix + "_sum_6_ns"] = sum(c["elapsed_ns"] for c in group) if eligible else None
                row[prefix + "_warm_sum_ns"] = sum(c["elapsed_ns"] for c in group[2:]) if eligible else None
                row[prefix + "_pass_1_ns"] = median(c["elapsed_ns"] for c in group[:3]) if eligible else None
                row[prefix + "_pass_2_ns"] = median(c["elapsed_ns"] for c in group[3:]) if eligible else None
                if group[0]["response_bytes"] is None:
                    row[prefix + "_drop_ns"] = median(c["drop_ns"] for c in group[2:]) if eligible else None
            for phase in ("warm", "first", "second", "pass_1", "pass_2", "sum_6"):
                a, b = (row[f"{arm}_{phase}_ns"] for arm in ("tl", "ox"))
                ratio = "ox_over_tl" if phase == "warm" else phase + "_ox_over_tl"
                row[ratio] = b / a if a and b else None
            pairs.append(row)
    return pairs, accepted


def profile(suite, sessions, strict):
    for engine in (d.TL, d.OX):
        pool = [c for r, calls, _ in sessions if r["engine"] == engine for c in calls]
        for phase, ids in PHASES.items():
            scheduled = [c for c in pool if c["ordinal"] in ids]
            for cohort in ("all_labels", "strict_common"):
                selected = [x for x in scheduled if cohort == "all_labels" or x["label"] in strict]
                outcomes = Counter(c["status"] for c in selected)
                successes = [r["elapsed_ns"] for r in selected if r["status"] == d.GOOD]
                elapsed = [r["elapsed_ns"] for r in selected if r["elapsed_ns"] is not None]
                other = len(selected) - len(successes) - outcomes["wrong"] - outcomes["blocked"]
                yield dict(
                    suite=suite, engine=engine, phase=phase, cohort=cohort,
                    scheduled=len(scheduled), selected=len(selected), elapsed_count=len(elapsed),
                    matched=len(successes), wrong=outcomes["wrong"], blocked=outcomes["blocked"], other=other,
                    zero_elapsed=elapsed.count(0), elapsed_sum_ns=sum(elapsed), matched_sum_ns=sum(successes),
                    matched_p50_ns=nearest(successes, 50), matched_p95_ns=nearest(successes, 95),
                    matched_p99_ns=nearest(successes, 99),
                )


def resources(mode, run, calls, eligible):
    triples, source_bytes = d.DATASETS[run["suite"]]
    stages = {s["action"]: s for s in run["stages"]}
    load = stages.get("build", stages.get("load"))
    follow = stages.get("optimize")
    prepared = run["image_status"] == "ok"
    prepare = [load, follow] if follow else [load]
    charged = sum(s["elapsed_ns"] for s in prepare)
    store = run["store_bytes"]
    gates = run["probes"]
    success = sum(c["status"] == d.GOOD for c in calls)
    drains = sum(c["elapsed_ns"] or 0 for c in calls)
    owner = stages.get("owned", {})
    clocked = sum(c["elapsed_ns"] is not None for c in calls)
    serial_rate = success * 1e9 / drains if eligible and clocked == len(calls) and drains else None

    def field(name, key="elapsed_ns"):
        return stages.get(name, {}).get(key)
    return dict(
        suite=run["suite"], pair=run["pair"], position=run["position"], engine=run["engine"],
        graph_triples=triples, graph_bytes=source_bytes, completed_image=int(prepared),
        store_bytes=store, bytes_per_triple=(store / triples if prepared else None),
        build_or_load_ns=load["elapsed_ns"], optimize_ns=field("optimize"),
        prep_total_ns=charged, prep_triples_per_s=triples * 1e9 / charged if prepared else None,
        prep_rss_bytes=max(s["peak_rss_bytes"] for s in prepare),
        prep_visible_sample_max_bytes=max(s["visible_bytes"] for s in prepare),
        prep_dot_file_sample_max_bytes=max(s["dot_file_bytes"] for s in prepare),
        verify_ns=field("verify"), verify_rss_bytes=field("verify", "peak_rss_bytes"),
        ready_ns=run["ready_ns"], gate_calls=len(gates),
        gate_matches=sum(g["status"] == d.GOOD for g in gates),
        gate_elapsed_ns=sum(g["elapsed_ns"] or 0 for g in gates),
        probe_owner_ns=field("probe"), owner_process_ns=field("owned"),
        owner_peak_rss_bytes=owner.get("peak_rss_bytes"),
        http_sampled_max_rss_bytes=run["http_sampled_max_rss_bytes"],
        server_or_owner_ok=int(eligible), attempts=len(calls),
        matched=success, clocked=clocked, matched_per_serial_query_s=serial_rate,
        query_elapsed_ns=drains, session_ns=run["session_ns"],
        session_matches_per_s=success * 1e9 / run["session_ns"] if eligible else None,
        owner_matches_per_s=success * 1e9 / owner["elapsed_ns"] if mode == "Owned" and eligible else None,
    )


def tables(header, rows):
    grouped = d.validate(header, rows)
    mode = header["interface"]
    pairs, phases, lifecycle = [], [], []
    for suite in d.suite_order(mode):
        group = [(r, batch, ok) for r, batch, ok in grouped if r["suite"] == suite]
        ratios, allowed = paired(suite, group)
        pairs.extend(ratios)
        phases.extend(profile(suite, group, allowed))
        lifecycle.extend(resources(mode, *record) for record in group)
    d.require(sum(x["scheduled"] for x in pairs) == sum(x["attempts"] for x in lifecycle)
              == len(rows), "acquisition totals changed")
    return pairs, phases, lifecycle
