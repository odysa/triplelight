# Reporting formulas from the sealed acquisition kit, adapted to the offline record API.
"""Explicit denominators, losses and per-API summaries over the checked public ledger."""

from collections import Counter, defaultdict
import csv

import contract as p
import observed

PERIODS = ("all", "first", "repeat")
KEYS = ("case", "api", "cache", "warmup", "calls")
CLOCKS = ("api_ns", "wall_ns", "exchange_ns")


def quantile(values, percent):
    return sorted(values)[(len(values) * percent + 99) // 100 - 1] if values else None


def rate(n, total):
    return n * 1e9 / total if total else None


def save(out, name, rows):
    with (out / (name + ".csv")).open("x", newline="") as f:
        if rows:
            writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
            writer.writeheader()
            for row in rows:
                writer.writerow(
                    {k: format(v, ".12g") if type(v) is float else v for k, v in row.items()}
                )


def chosen(w, period):
    return [
        c
        for c in w["details"]
        if not c["warmup"] and (period == "all" or (period == "first") == (c["index"] == 0))
    ]


def span(rows):
    return sum(x["exchange_ns"] + (x["gap_ns"] if i else 0) for i, x in enumerate(rows))


def identity(cases, job):
    q = cases[job["case"]]
    return dict(id=q["id"], offset=q["offset"], limit=q["limit"], **{k: job[k] for k in KEYS})


def clock_summary(label, values):
    q = {label + "_p" + str(i) + "_ns": quantile(values, i) for i in (50, 95, 99)}
    q[label + "_total_ns"] = sum(values) if values else None
    q[label + "_qps"] = rate(len(values), sum(values))
    return q


def arm_fields(job):
    arm = job["arm"]
    return dict(arm=arm, layout=p.layout(arm), policy=p.policy(arm))


def contrast(trial, control):
    a, b = trial["arm"], control["arm"]
    kind = (
        "layout"
        if p.policy(a) == p.policy(b)
        else "reader"
        if p.layout(a) == p.layout(b)
        else "combined"
    )
    return dict(
        trial=a,
        control=b,
        kind=kind,
        trial_layout=p.layout(a),
        control_layout=p.layout(b),
        trial_policy=p.policy(a),
        control_policy=p.policy(b),
    )


def selection(cases, group, trusted, results):
    j = group[0]["job"]
    admitted = [w for w in group if w["ok"] and trusted]
    elapsed = sum(w.get("elapsed_ns", 0) for w in group)
    credit = len(admitted) * j["calls"]
    for period in PERIODS:
        blocks = [chosen(w, period) for w in admitted]
        valid = [x for rows in blocks for x in rows]
        calls = [x for w in group for x in chosen(w, period)]
        if not calls:
            continue
        windows = sum(span(rows) for rows in blocks)
        row = dict(
            **identity(cases, j),
            **arm_fields(j),
            period=period,
            slots=len(group),
            diagnostic_route=route(group[0], results),
            admitted_slots=len(admitted),
            blocked_slots=sum("blocked" in w for w in group),
            scheduled=len(calls),
            issued=sum(x["status"] != "unissued" for x in calls),
            valid=sum(x["valid"] for x in calls),
            credited=len(valid),
            failures=sum(x["status"] != "unissued" and not x["valid"] for x in calls),
            timeouts=sum(x["status"] in ("timeout", "client_timeout") for x in calls),
        )
        for key in CLOCKS:
            row.update(clock_summary(key[:-3], [x[key] for x in valid]))
        row.update(
            window_ns=windows or None,
            window_qps=rate(len(valid), windows),
            elapsed_ns=elapsed or None,
            elapsed_qps=rate(credit, elapsed) if trusted else None,
            worker_qps=rate(credit, sum(w["worker_ns"] for w in admitted)),
            startup_p50_ns=quantile([w["startup_ns"] for w in admitted], 50),
            rss_bytes=max((w["rss_bytes"] for w in admitted), default=None),
            all_rss_bytes=max((w["rss_bytes"] for w in group if "rss_bytes" in w), default=None),
            scratch_peak_bytes=max(
                (w["scratch_peak"] for w in group if "scratch_peak" in w), default=None
            ),
        )
        yield row


def ratio_stats(label, pairs):
    ratios = [a / b for a, b in pairs]
    sums = [sum(vals) for vals in zip(*pairs)] if pairs else None
    out = {label + "_ratio_p" + str(n): quantile(ratios, n) for n in (50, 95, 99)}
    out[label + "_ratio_total"] = sums[0] / sums[1] if sums else None
    out[label + "_wins"] = sum(q < 1 for q in ratios)
    out[label + "_losses"] = sum(q > 1 for q in ratios)
    return out


def comparison(cases, blocks, results):
    trial, control, _ = blocks[0]
    j = trial["job"]
    for period in PERIODS:
        if not chosen(trial, period):
            continue
        valid = [(chosen(a, period), chosen(b, period)) for a, b, ok in blocks if ok]
        row = dict(
            **identity(cases, j),
            **contrast(j, control["job"]),
            period=period,
            trial_route=route(trial, results),
            control_route=route(control, results),
            planned_blocks=len(blocks),
            credited_blocks=len(valid),
            credited_calls=sum(len(rows[0]) for rows in valid),
        )
        for key in CLOCKS:
            times = [(sum(x[key] for x in a), sum(x[key] for x in b)) for a, b in valid]
            row.update(ratio_stats(key[:-3], times))
        row.update(ratio_stats("window", [(span(a), span(b)) for a, b in valid]))
        yield row


def reason(pair, left, right, trusted):
    if not trusted:
        return "untrusted"
    if pair["credited"]:
        return "ok"
    if not left["ok"] and not right["ok"]:
        return "both_ineligible"
    if not left["ok"]:
        return "trial_ineligible"
    if not right["ok"]:
        return "control_ineligible"
    if not pair.get("same_bag"):
        return "bag_changed"
    if not pair.get("same_order"):
        return "order_changed"
    if not pair.get("same_columns"):
        return "columns_changed"
    return "bytes_changed"


def storage(out, inventory):
    rows = []
    for name in p.LAYOUTS:
        files = inventory[name]["bytes"]
        total = sum(files.values())
        dictionary = files[p.DICT]
        metadata = files.get("MANIFEST", 0)
        numeric = total - dictionary - metadata
        n = inventory["triples"]
        rows.append(
            dict(
                layout=name,
                triples=n,
                numeric_bytes=numeric,
                dictionary_bytes=dictionary,
                manifest_bytes=metadata,
                total_bytes=total,
                numeric_bytes_per_triple=numeric / n,
                total_bytes_per_triple=total / n,
            )
        )
    save(out, "storage", rows)


def layout_rows(cases, results, trusted, providers=False):
    """Compare fixed policy across stores, or compare weighted methods on SEG."""
    labels = p.PROVIDERS if providers else ("v5", "seg")
    kind = "provider" if providers else "layout"
    groups = defaultdict(lambda: {name: [] for name in labels})
    for worker in results:
        j = worker["job"]
        if (j["arm"] in p.PROVIDERS) != providers:
            continue
        key = tuple(j[k] for k in KEYS) + (j["block"], j["phase"])
        if not providers:
            key += (p.policy(j["arm"]),)
        groups[key][j["arm"] if providers else p.layout(j["arm"])].append(worker)
    for key, sides in sorted(groups.items()):
        group = sides[labels[0]] + sides[labels[1]]
        j = group[0]["job"]
        out = dict(**identity(cases, j), phase=j["phase"], block=j["block"])
        if providers:
            out.update(trial=p.SPARSE, control=p.WEIGHTED)
        else:
            out.update(policy=p.policy(j["arm"]))
        for label, workers in sides.items():
            out[label + "_slots"] = " ".join(str(x["slot"]) for x in workers)
            out[label + "_outcomes"] = " ".join(x["reason"] for x in workers)
            if providers:
                out[label + "_routes"] = " ".join(route(x, results) for x in workers)
        out.update(
            same_order=None,
            same_bag=None,
            same_columns=None,
            same_body=None,
            api_ratio=None,
            wall_ratio=None,
        )
        if not trusted:
            outcome = "untrusted"
        elif not all(sides.values()):
            outcome = "missing_" + kind
        elif not all(len(g) == 1 for g in sides.values()):
            outcome = "ambiguous_" + kind
        elif not all(w["ok"] for w in group):
            outcome = "failed_" + kind
        else:
            old, new = [chosen(w, "all") for w in group]
            for field in ("order", "bag", "columns", "body"):
                out["same_" + field] = all(a[field] == b[field] for a, b in zip(old, new, strict=True))
            if not all(out["same_" + k] for k in ("order", "bag", "columns", "body")):
                outcome = "answer_changed"
            elif providers and has_fallback(group, results):
                outcome = "provider_fallback"
            elif j["phase"] == "diag":
                outcome = "agreement"
            else:
                outcome = "paired"
                for clock in ("api", "wall"):
                    totals = [sum(x[clock + "_ns"] for x in rows) for rows in (new, old)]
                    out[clock + "_ratio"] = totals[0] / totals[1]
        yield dict(out, outcome=outcome)


def has_fallback(workers, results):
    return any(route(w, results).startswith("fallback_") for w in workers)


def suffix_report(fixed, t, reason):
    f, n, e = (t.get("page_suffix_" + key) for key in ("fetched", "rows", "examined"))
    coverage = (
        "instrumented"
        if None not in (f, n, e)
        else "partial"
        if f is not None or e is not None
        else "legacy"
        if n is not None
        else "missing"
    )
    complete = coverage == "instrumented" and reason == "ok"
    return dict(
        **fixed,
        reason=reason,
        coverage=coverage,
        page_suffix_seeks=t.get("page_suffix_seeks"),
        page_suffix_used=t.get("page_suffix_used"),
        page_suffix_weight=t.get("page_suffix_weight"),
        suffix_fetched=f,
        page_suffix_rows=n,
        suffix_examined=e,
        batch_rejected_rows=f - n if complete else None,
        unexamined_rows=n - e if complete else None,
    )


def route(worker, results):
    return observed.route(results[worker["job"]["diagnostic"]])


def resources(cases, results, trusted):
    """Show overhead per process, separate from match-restricted data."""
    for worker in results:
        j = worker["job"]
        stats = {k: worker.get(k) for k in p.USAGE}
        for key in ("rss", "anon", "file", "io_read", "rchar"):
            old, new = (worker.get(f"{stage}_{key}_bytes") for stage in ("ready", "last"))
            stats[key + "_delta_bytes"] = new - old if old is not None and new is not None else None
        start = None
        if worker["ok"] and trusted:
            first = worker["details"][0]
            start = worker["startup_ns"] + first["gap_ns"] + first["exchange_ns"]
        yield dict(
            slot=worker["slot"],
            **identity(cases, j),
            **arm_fields(j),
            phase=j["phase"],
            block=j["block"],
            reason=worker["reason"],
            diagnostic_route=route(worker, results),
            launch_to_call0_ns=start,
            **stats,
        )


def weighted_coverage(cases, results, trusted):
    """No fictional V5 counterpart. Retain all diagnostic and timing outcomes."""
    groups = defaultdict(list)
    for w in results:
        if w["job"]["arm"] in p.PROVIDERS:
            groups[w["job"]["diagnostic"]].append(w)
    for d, group in sorted(groups.items()):
        diag = results[d]
        j = diag["job"]
        timed = [w for w in group if w["job"]["phase"] == "timed"]
        ok = [w for w in timed if w["ok"] and trusted]
        yield dict(
            id=cases[j["case"]]["id"],
            offset=cases[j["case"]]["offset"],
            limit=cases[j["case"]]["limit"],
            api=j["api"],
            case=j["case"],
            **arm_fields(j),
            diagnostic=d,
            diagnostic_reason=diag["reason"],
            route=observed.route(diag),
            timed_slots=len(timed),
            credited_slots=len(ok),
            blocked_slots=sum("blocked" in w for w in timed),
            failed_slots=sum(not w["ok"] and "blocked" not in w for w in timed),
            planned_calls=sum(w["job"]["calls"] for w in timed),
            credited_calls=sum(w["job"]["calls"] for w in ok),
        )


def side(workers):
    """Both sides receive exactly the same admitted case/block keys."""
    rows = [c for w in workers for c in chosen(w, "all")]
    window = sum(span(chosen(w, "all")) for w in workers)
    metrics = dict(
        api_qps=rate(len(rows), sum(c["api_ns"] for c in rows)),
        window_qps=rate(len(rows), window),
        worker_qps=rate(len(rows), sum(w["worker_ns"] for w in workers)),
        startup_p50_ns=quantile([w["startup_ns"] for w in workers], 50),
        process_peak_bytes=max((w["rss_bytes"] for w in workers), default=None),
    )
    for period in ("first", "repeat"):
        timings = [c["api_ns"] for w in workers for c in chosen(w, period)]
        metrics[period + "_p50_ns"] = quantile(timings, 50)
    return metrics


def presentation(cases, results, paired, trusted):
    """Only designated contrasts with a unique slot on each side."""
    groups = defaultdict(list)
    for item in paired:
        a, b = (results[item[k]] for k in ("trial", "control"))
        j = a["job"]
        if j["arm"] not in p.PROVIDERS and item["kind"] != "layout":
            continue
        tag = cases[j["case"]]["id"]
        key = (
            tag,
            cases[j["case"]]["limit"],
            j["api"],
            j["cache"],
            j["warmup"],
            j["calls"],
            j["arm"],
            b["job"]["arm"],
        )
        groups[key].append((a, b, item))
    for (tag, limit, api, cache, warmup, calls, trial, control), group in sorted(groups.items()):
        valid = [(a, b) for a, b, v in group if trusted and v["credited"]]
        kept = [(a, b) for a, b in valid if not has_fallback((a, b), results)]
        windows = ("weighted_window", "sparse_window", "sparse_window_frontier")
        frontier = ("sparse_frontier", "sparse_window_frontier")
        row = dict(
            id=tag,
            limit=limit,
            api=api,
            cache=cache,
            warmup=warmup,
            calls=calls,
            **contrast(group[0][0]["job"], group[0][1]["job"]),
            trusted=trusted,
            overlap_blocks=len(group),
            trial_failed_or_blocked=sum(not a["ok"] for a, b, v in group),
            control_failed_or_blocked=sum(not b["ok"] for a, b, v in group),
            unequal_answers=sum(
                trusted and a["ok"] and b["ok"] and not v["credited"] for a, b, v in group
            ),
            checked_pairs=len(valid),
            paired_fallbacks=len(valid) - len(kept),
            shown_pairs=len(kept),
            shown_calls_per_arm=len(kept) * calls,
            shown_offsets=len({a["job"]["case"] for a, b in kept}),
            window_pairs=sum(route(a, results) in windows for a, b in kept),
            control_window_pairs=sum(route(b, results) in windows for a, b in kept),
            frontier_pairs=sum(route(a, results) in frontier for a, b in kept),
            scratch_denied_pairs=sum(route(a, results) == "sparse_denied" for a, b in kept),
        )
        for i, label in enumerate(("trial", "control")):
            for name, value in side([ab[i] for ab in kept]).items():
                row[label + "_" + name] = value
        for name in ("api", "worker"):
            row[name + "_time_ratio"] = (
                row["control_" + name + "_qps"] / row["trial_" + name + "_qps"] if kept else None
            )
        yield row


def render(out, cases, results, qa, paired, strict=False):
    trusted = qa["trusted"]
    groups, comparisons = defaultdict(list), defaultdict(list)
    diagnoses, errors, pairs = [], [], []
    excerpts, suffixes = [], []
    for item in results:
        j = item["job"]
        fixed = dict(
            slot=j["slot"],
            **identity(cases, j),
            **arm_fields(j),
            block=j["block"],
            diagnostic_route=route(item, results),
        )
        if j["phase"] == "diag":
            x = item["details"][0]
            t = x.get("trace", {})
            info = x.get("factor", {"scope": "unavailable"})
            excerpts.append(dict(**fixed, status=x["status"], reason=item["reason"], **info))
            if p.policy(j["arm"]) == "suffix":
                suffixes.append(suffix_report(fixed, t, item["reason"]))
            diagnoses.append(
                dict(
                    **fixed,
                    status=x["status"],
                    reason=item["reason"],
                    rows=x.get("rows"),
                    api_ns=x.get("api_ns"),
                    wall_ns=x.get("wall_ns"),
                    rss_bytes=item.get("rss_bytes"),
                    scratch_bytes=item.get("scratch_peak"),
                    order=x.get("order"),
                    bag=x.get("bag"),
                    trace_scope=info["scope"],
                    trace_sha=info.get("line_sha"),
                    plan_us=t.get("us"),
                    plan_order=t.get("order"),
                    **{
                        k: t.get(k)
                        for k in ("active", "page_mode", "page_weighted", observed.DENIAL)
                        + observed.WORK
                    },
                )
            )
        else:
            groups[tuple(j[k] for k in KEYS) + (j["arm"],)].append(item)
        if not item["ok"]:
            d = results[j["diagnostic"]]
            errors.append(
                dict(
                    **fixed,
                    phase=j["phase"],
                    reason=item["reason"],
                    diagnostic=j["diagnostic"],
                    diagnostic_reason=d["reason"],
                    exit=item.get("exit"),
                    elapsed_ns=item.get("elapsed_ns"),
                    rss_bytes=item.get("rss_bytes"),
                    scratch_bytes=item.get("scratch_peak"),
                    statuses=" ".join(x["status"] for x in item["details"]),
                    causes=" ".join(x["reason"] for x in item["details"]),
                )
            )
    for item in paired:
        a, b = (results[item[k]] for k in ("trial", "control"))
        j = a["job"]
        comparisons[tuple(j[k] for k in KEYS) + (j["arm"], b["job"]["arm"])].append(
            (a, b, item["credited"])
        )
        pairs.append(
            dict(
                **identity(cases, j),
                **contrast(j, b["job"]),
                block=j["block"],
                trial_route=route(a, results),
                control_route=route(b, results),
                trial_slot=a["slot"],
                control_slot=b["slot"],
                trial_first=a["slot"] < b["slot"],
                same_order=item.get("same_order"),
                same_bag=item.get("same_bag"),
                same_columns=item.get("same_columns"),
                same_body=item.get("same_body"),
                reason=reason(item, a, b, trusted),
                api_ratio=item.get("api_ratio"),
                wall_ratio=item.get("wall_ratio"),
            )
        )
    cross = list(layout_rows(cases, results, trusted))
    p.require(
        sum(x["outcome"] == "paired" for x in cross)
        == sum(x["kind"] == "layout" and x["credited"] for x in paired),
        "layout overlap",
    )
    coverage = list(weighted_coverage(cases, results, trusted))
    providers = list(layout_rows(cases, results, trusted, providers=True))
    panels = list(presentation(cases, results, paired, trusted))
    p.require(
        sum(x["outcome"] == "paired" for x in providers)
        == sum(x["shown_pairs"] for x in panels if (x["control"], x["trial"]) == p.PROVIDERS),
        "provider overlap",
    )
    p.write(out / "plan_traces.jsonl", b"".join(p.wire(r) for r in excerpts))
    save(out, "suffix", suffixes)
    save(out, "providers", providers)
    save(out, "weighted", coverage)
    save(out, "resources", list(resources(cases, results, trusted)))
    save(out, "presentation", panels)
    save(out, "layout", cross)
    save(out, "work", diagnoses)
    save(out, "failures", errors)
    save(out, "blocks", pairs)
    save(
        out,
        "latency",
        [row for k in sorted(groups) for row in selection(cases, groups[k], trusted, results)],
    )
    save(
        out,
        "pairs",
        [row for k in sorted(comparisons) for row in comparison(cases, comparisons[k], results)],
    )
    by_phase = {}
    for phase in ("diag", "timed"):
        subset = [w for w in results if w["job"]["phase"] == phase]
        rows = [x for w in subset for x in w["details"]]
        attempted = [x for x in rows if x["status"] != "unissued"]
        by_phase[phase] = dict(
            slots=len(subset),
            scheduled=len(rows),
            issued=len(attempted),
            valid=sum(c["valid"] for c in rows),
            blocked=sum(w["reason"] == "blocked" for w in subset),
            timeouts=sum(c["status"] in ("timeout", "client_timeout") for c in attempted),
            reasons=dict(Counter(w["reason"] for w in subset)),
            statuses=dict(Counter(c["status"] for c in rows)),
            elapsed_ns=sum(w.get("elapsed_ns", 0) for w in subset),
        )
    outcomes = {
        phase: dict(Counter(x["outcome"] for x in cross if x["phase"] == phase))
        for phase in ("diag", "timed")
    }
    p.save(
        out / "summary.json",
        dict(
            qa,
            phases=by_phase,
            layout_outcomes=outcomes,
            provider_outcomes={
                phase: dict(Counter(x["outcome"] for x in providers if x["phase"] == phase))
                for phase in ("diag", "timed")
            },
            weighted_diagnostics=dict(Counter(x["route"] for x in coverage if x["arm"] == p.WEIGHTED)),
            sparse_diagnostics=dict(Counter(x["route"] for x in coverage if x["arm"] == p.SPARSE)),
            trace_scopes=dict(Counter(x["scope"] for x in excerpts)),
            require_suffix_counters=strict,
            suffix_coverage=dict(Counter(x["coverage"] for x in suffixes)),
            block_reasons=dict(Counter(x["reason"] for x in pairs)),
        ),
    )
