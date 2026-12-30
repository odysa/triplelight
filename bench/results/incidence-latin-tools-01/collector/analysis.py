"""Replay-only matched summaries. Every assigned slot and call survives."""
from collections import Counter
from statistics import median
import contract as c
from contract import require
import residency
import traces

ROUTES = {"fallback_unsupported", "fallback_shape", "suffix_used", "suffix_other",
          "weighted_window", "weighted_no_window"}
STATUS = {"unissued", "exception", "ok", "memory_limit", "storage_error", "timeout", "error",
          "invalid_answer", "unsupported", "syntax", "oversized_bytes", "oversized_rows",
          "transport_error", "unexpected_result", "worker_oom", "aborted", "process_exit", "protocol_error", "client_timeout"}
USAGE = ("worker_ns", "elapsed_ns", "startup_ns", "rss_bytes", "user_us", "system_us",
         "input_blocks", "output_blocks", "major_faults", "minor_faults", "scratch_peak",
         "samples", "call_span_ns", "exit", *residency.USAGE)
METRICS = ("first_api_ns", "repeat_api_ns", "total_api_ns", "total_wall_ns", "startup_ns", "worker_ns")
VS, VW, SS, SW = c.ARMS
CONTRASTS = ((VW, VS), (SW, SS), (SS, VS), (SW, VW))


def observe(row):
    j = row["job"]
    record = {k: j[k] for k in ("slot", "case", "api", "block", "arm", "phase", "cache")}
    prep = row.get("preparation", {})
    info = row["details"][0]
    return dict(record, ok=row["ok"], blocked="blocked" in row, errors=len(row["errors"]),
                resources={k: row[k] for k in USAGE if k in row}, prep_ns=prep.get("dt"),
                resident_pages=prep.get("passes"),
                route=info.get("route") if info.get("route") in ROUTES else None,
                trace=traces.clean(info.get("trace", {})),
                calls=[dict(index=d["index"], valid=d["valid"], reference=d.get("reference_match"),
                            status=d["status"] if d["status"] in STATUS else "other",
                            rows=d.get("rows"), api_ns=d.get("api_ns"), wall_ns=d.get("wall_ns"),
                            http_code=d.get("http_status"), exchange_ns=d.get("exchange_ns"), gap_ns=d.get("gap_ns"),
                            body_matches_previous=(d["body"] == c.cases()[j["case"]]["body_sha256"]
                                                   if "body" in d else None))
                       for d in row["details"]])


def stats(values):
    if not values:
        return dict(n=0, sum_ns=0)
    v = sorted(values)
    n = len(v)
    return dict(n=n, sum_ns=sum(v), calls_per_api_second=n * 1e9 / sum(v),
                **{f"p{k}_ns": v[(k*n + 99) // 100 - 1] for k in (50, 95, 99)})


def timing(rows):
    calls = [d for r in rows for d in r["calls"]]
    first = [d["api_ns"] for d in calls if d["index"] == 0]
    repeat = [d["api_ns"] for d in calls if d["index"] > 0]
    api_prefix = [sum(d["api_ns"] for d in calls if d["index"] < k) for k in range(1, 5)]
    launch_prefix = [sum(r["resources"]["startup_ns"] for r in rows) +
                     sum(d["gap_ns"] + d["exchange_ns"] for d in calls if d["index"] < k)
                     for k in range(1, 5)]
    return dict(api_prefix=api_prefix, launch_prefix=launch_prefix,
                first_api_ns=sum(first), repeat_api_ns=sum(repeat),
                total_api_ns=sum(first) + sum(repeat), total_wall_ns=sum(d["wall_ns"] for d in calls),
                startup_ns=sum(r["resources"]["startup_ns"] for r in rows),
                worker_ns=sum(r["resources"]["worker_ns"] for r in rows),
                max_rss_bytes=max(r["resources"]["rss_bytes"] for r in rows),
                max_scratch_bytes=max(r["resources"]["scratch_peak"] for r in rows),
                first=stats(first), repeat=stats(repeat), pooled=stats(first + repeat))


def coverage(cells):
    details = [d for r in cells for d in r["calls"]]
    return dict(slots=len(cells), accepted=sum(r["ok"] for r in cells),
                blocked=sum(r["blocked"] for r in cells), assigned=len(details),
                status=Counter(d["status"] for d in details),
                diagnostic_routes=Counter(r["route"] or "unknown" for r in cells if r["phase"] == "diag"),
                http_codes=Counter(str(d["http_code"]) for d in details if d["http_code"] is not None),
                reference_matches=sum(d["reference"] is True for d in details),
                valid=sum(d["valid"] for d in details),
                invalid_or_missing=sum(not d["valid"] for d in details))


def witness(diag):
    if not (diag[VW]["ok"] and diag[SW]["ok"]):
        return dict(matched=False, reason="ineligible")
    v, s = (diag[arm]["trace"] for arm in (VW, SW))
    same = ("page_weighted_windows", "page_weighted_slots", "page_weighted_outer", "page_skipped",
            "out", "page_first")
    differing = [k for k in same if v[k] != s[k]]
    if v["page_weighted_scratch"] != 2 * s["page_weighted_scratch"]:
        differing.append("scratch_width")
    if v["page_weighted_groups"] < s["page_weighted_groups"]:
        differing.append("v5_groups_below_seg")
    return dict(matched=not differing, discrepancies=differing)


def contrasts(panel, metric):
    if not panel:
        return None
    totals = {arm: sum(cell[arm][metric] for cell in panel.values()) for arm in c.ARMS}
    pairs = {}
    for a, b in CONTRASTS:
        ratios = [cell[a][metric] / cell[b][metric] for cell in panel.values()]
        pairs[a + "_over_" + b] = dict(
            total_ratio=totals[a] / totals[b], median_case_ratio=median(ratios),
            wins=sum(r < 1 for r in ratios), ties=sum(r == 1 for r in ratios),
            losses=sum(r > 1 for r in ratios), worst_ratio=max(ratios))
    return dict(totals=totals, pairs=pairs,
                interaction_ratio=(totals[SW] * totals[VS]) / (totals[SS] * totals[VW]),
                interaction_ns=totals[SW] - totals[SS] - totals[VW] + totals[VS])


def observed_prefixes(panel, clock):
    """First k=1..4 *observed* calls only. Avoid extrapolating a warm mean."""
    if not panel:
        return None
    times = {arm: [sum(case[arm][clock][i] for case in panel.values())
                   for i in range(4)] for arm in c.ARMS}
    result = {}
    # SW vs VS corresponds to the older combined contrast. Keep it separate.
    for a, b in (*CONTRASTS, (SW, VS)):
        ratios = [x / y for x, y in zip(times[a], times[b], strict=True)]
        min_k = next((i+1 for i in range(4) if max(ratios[i:]) < 1), None)
        result[a + "_over_" + b] = dict(ratios=ratios, first_lead_through_four=min_k,
                                        combined=(a, b) == (SW, VS))
    return result


def matched(grid, cases, blocks):
    panel = {i: {arm: timing([grid[i, arm, b] for b in blocks]) for arm in c.ARMS}
             for i in cases}
    latencies = {}
    for arm in c.ARMS:
        calls = [d for i in cases for b in blocks for d in grid[i, arm, b]["calls"]]
        latencies[arm] = dict(pooled=stats([d["api_ns"] for d in calls]),
                              first=stats([d["api_ns"] for d in calls if d["index"] == 0]),
                              repeat=stats([d["api_ns"] for d in calls if d["index"] > 0]))
    return dict(panel={str(i): value for i, value in panel.items()}, latency=latencies, counts=len(panel),
                prefixes={k: observed_prefixes(panel, k) for k in ("api_prefix", "launch_prefix")},
                effects={m: contrasts(panel, m) for m in METRICS})


def summarize(rows, design, trusted):
    require(len(rows) == len(c.batch(design)["slots"]), "assigned workers")
    for ix, (job, row) in enumerate(zip(c.batch(design)["slots"], rows, strict=True)):
        fixed = ("api", "arm", "block", "case", "cache", "phase")
        require(row["slot"] == ix and all(job[k] == row[k] for k in fixed), "schedule mismatch")
        require([d["index"] for d in row["calls"]] == list(range(job["calls"])), "call denominator")
        if row["ok"]:
            require(not row["blocked"] and not row["errors"] and
                    all(d["status"] == "ok" and d["valid"] and d["reference"] is True
                        and 0 < d["api_ns"] <= d["wall_ns"] for d in row["calls"]), "admission")
    out = dict(complete=trusted and all(r["ok"] for r in rows), trusted=trusted, design=design,
               coverage=coverage(rows), interfaces={})
    out["switch_off"] = c.SWITCH_OFF
    if c.SWITCH_OFF:
        require(design == "probe", "switch-off timing forbidden")
        out["negative_witness"] = trusted and all(
            (not r["ok"] and r["errors"] == 1 and r["route"] == "fallback_unsupported"
             and r["calls"][0]["reference"] is True and r["calls"][0]["status"] == "ok")
            if r["arm"] == VW else r["ok"] for r in rows)
    for api in c.APIS:
        grid = {(r["case"], r["arm"], r["block"]): r for r in rows if r["api"] == api}
        info = {}
        out["interfaces"][api] = info
        info["coverage"] = {arm: {phase: coverage([r for r in grid.values()
                              if r["arm"] == arm and r["phase"] == phase])
                              for phase in ("diag", "timed")} for arm in c.ARMS}
        ids = list(range(len(c.cases())))
        info["witnesses"] = {str(i): witness({a: grid[i, a, 0] for a in c.ARMS}) for i in ids}
        if not trusted or design == "probe":
            continue
        blocks = list(range(1, c.BLOCKS[design]+1))
        good = [i for i in ids if all(grid[i, a, b]["ok"] for a in c.ARMS for b in [0, *blocks])]
        info["unmatched"] = [i for i in ids if i not in good]
        info["complete_cases"] = matched(grid, good, blocks)
        info["blocks"] = {str(b): matched(grid, good, [b]) for b in blocks}
        info["groups"] = {g: matched(grid, [i for i in good if c.cases()[i]["group"] == g], blocks)
                          for g in ("head", "interior", "tail", "beyond")}
        info["sources"] = {q: matched(grid, [i for i in good if c.cases()[i]["id"] == q], blocks)
                           for q in ("155", "158")}
    out["weighted_work_matches"] = all(
        w["matched"] for data in out["interfaces"].values() for w in data["witnesses"].values())
    return out


def report(destination, design, rows, trusted, anchors):
    observed = [observe(r) for r in rows]
    summary = summarize(observed, design, trusted)
    destination.mkdir(mode=0o700)
    files = {"workers.jsonl": b"".join(map(c.wire, observed)),
             "summary.json": c.wire(summary), "anchors.json": c.wire(anchors)}
    for name, data in files.items():
        with (destination / name).open("xb") as f:
            f.write(data)
    seal = "".join(f"{c.sha(destination / name)}  {name}\n" for name in sorted(files))
    (destination / "SHA256SUMS").write_bytes(seal.encode("ascii"))
    return not c.SWITCH_OFF and summary["complete"] and summary["weighted_work_matches"]
