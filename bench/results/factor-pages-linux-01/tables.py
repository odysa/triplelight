"""Historical six-table formulas adapted from TripleLight's sealed measurement kit.

Only the checked record interface and serializer come from the offline replay.
"""

from collections import Counter, defaultdict
import csv

import ledger as p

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


def selection(cases, group, trusted):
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
            arm=j["arm"],
            period=period,
            slots=len(group),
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


def comparison(cases, blocks):
    trial, control, _ = blocks[0]
    j = trial["job"]
    for period in PERIODS:
        if not chosen(trial, period):
            continue
        valid = [(chosen(a, period), chosen(b, period)) for a, b, ok in blocks if ok]
        row = dict(
            **identity(cases, j),
            trial=j["arm"],
            control=control["job"]["arm"],
            period=period,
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
    return "columns_changed"


def render(out, cases, results, qa, paired):
    trusted = qa["trusted"]
    groups, comparisons = defaultdict(list), defaultdict(list)
    diagnoses, errors, pairs = [], [], []
    for item in results:
        j = item["job"]
        fixed = dict(slot=j["slot"], **identity(cases, j), arm=j["arm"], block=j["block"])
        if j["phase"] == "diag":
            x = item["details"][0]
            t = x.get("trace", {})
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
                    **{k: t.get(k) for k in ("active", "page_mode") + p.WORK},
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
                trial=j["arm"],
                control=b["job"]["arm"],
                block=j["block"],
                trial_slot=a["slot"],
                control_slot=b["slot"],
                trial_first=a["slot"] < b["slot"],
                reason=reason(item, a, b, trusted),
                api_ratio=item.get("api_ratio"),
                wall_ratio=item.get("wall_ratio"),
            )
        )
    save(out, "work", diagnoses)
    save(out, "failures", errors)
    save(out, "blocks", pairs)
    save(out, "latency", [row for k in sorted(groups) for row in selection(cases, groups[k], trusted)])
    save(out, "pairs", [row for k in sorted(comparisons) for row in comparison(cases, comparisons[k])])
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
    p.save(
        out / "summary.json",
        dict(qa, phases=by_phase, block_reasons=dict(Counter(x["reason"] for x in pairs))),
    )
