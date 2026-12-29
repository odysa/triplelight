"""Deterministic machine tables and reader-facing summaries."""

import csv
from io import StringIO
from statistics import median

import protocol as p


def tsv(rows):
    out = StringIO()
    writer = csv.DictWriter(out, fieldnames=list(rows[0]), delimiter="\t", lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue().encode()


def checked_calls(calls, items):
    """The first columns recreate the archived table. New fields avoid trailing empty columns."""
    rows = []
    for row in calls:
        source = items[row["slot"]]["receipt"]["calls"][row["pos"]]
        p.check(source["body"] == row["body"] and source["case"] == row["case"], "response join")
        rows.append(dict(**row, begin_ns=source["begin"], end_ns=source["end"], stderr_end=source["stderr_end"],
                         request_sha256=source["sent"]))
    return rows


def workers(data, items):
    result = []
    for w, item in zip(data["workers"], items, strict=True):
        r = item["receipt"]
        row = {key: w[key] for key in ("slot", "phase", "block", "cache_mb", "panel", "arm")}
        row.update(start_ns=r["start"], ready_ns=r["ready_ns"], end_ns=r["end"], open_ns=w["open_ns"],
                   elapsed_ns=w["elapsed_ns"], exit=w["exit"], rss_bytes=w["rss"],
                   user_us=w["user_us"], kernel_us=w["kernel_us"], errors=len(w["errors"]))
        for boundary in ("before", "after"):
            for lag, value in zip((1, 5, 15), w["load_"+boundary], strict=True):
                row[f"load_{boundary}_{lag}m"] = value
        row.update(stderr_sha256=r["log_sha"], private_receipt_sha256=w["receipt"])
        result.append(row)
    return result


def traces(data, calls):
    names = ("SPO", "SOP", "PSO", "POS", "OSP", "OPS", "term", "id", "quads")
    records, caches = [], []
    for worker in data["routes"]:
        for pos, trace in enumerate(worker["calls"]):
            call = calls[worker["slot"]*3+pos]
            key = {k: call[k] for k in ("slot", "phase", "cache_mb", "panel", "arm", "pos", "role", "case")}
            route = {k: trace[k] for k in ["entry", "request", "effective", "status", "route"]+p.COUNTERS}
            records.append(dict(**key, **route))
            for number, (name, values) in enumerate(zip(names, trace["cache"], strict=True)):
                counts = dict(zip(("hits", "misses", "read_calls", "bytes", "evictions"), values, strict=True))
                caches.append(dict(**key, cache_slot=number, index=name, **counts))
    p.check(len(records) == 108 and len(caches) == 972, "diagnostic coverage")
    return records, caches


def oracle(calls, bodies):
    output = []
    for name in p.CASES:
        rows = [call for call in calls if call["case"] == name]
        digest = rows[0]["body"]
        body = bodies[digest]
        checked = p.grade(name, body)
        p.check(all(r["body"] == digest and r["ordered"] == checked["ordered"] and r["bag"] == checked["bag"]
                    for r in rows), "answer equivalence")
        output.append(dict(case=name, calls=len(rows), timed=sum(r["phase"] == "timed" for r in rows),
                           rows=checked["rows"], body_bytes=len(body), body_sha256=digest,
                           ordered_sha256=checked["ordered"], bag_sha256=checked["bag"],
                           original_rq_sha256=p.REQUESTS[name], flattened_rq_sha256=p.sha(p.query(name))))
    return output


def vector_summaries(data, pairs):
    from statistics import geometric_mean
    summaries, variations, targets = {}, [], []
    for family in ("contrasts", "controls", "crossings"):
        results = []
        for number, r in enumerate(data[family]):
            effect = f"{family[:3] if family != 'controls' else 'ctl'}-{number:02}"
            row = dict(effect=effect)
            if family == "contrasts":
                row.update(panel=r["panel"], cache_mb=r["cache_mb"], measure=r["measure"])
                selected = [pair for pair in pairs if all(pair[k] == r[k] for k in ("panel", "cache_mb", "measure"))]
                p.check([pair["FO_over_OO"] for pair in selected] == r["by_block"], "pair sequence")
                diffs = [v["FO_minus_OO"] for v in selected]
                row.update(median_delta_ns=median(diffs), total_delta_ns=r["total_delta_ns"], pooled=r["pooled"])
                for arm in p.ARMS:
                    group = r["first"][arm]
                    row[f"{arm}_first_ratio"] = group["ratio"]
                    row[f"{arm}_first_losses"] = group["losses"]
                if r["measure"] == "target":
                    target = dict(effect=effect, panel=r["panel"], cache_mb=r["cache_mb"])
                    for arm in p.ARMS:
                        values = [v[arm] for v in selected]
                        target[arm+"_geomean_ms"] = f"{geometric_mean(values)/1e6:.6f}"
                        target[arm+"_median_ns"] = median(values)
                    target.update(median_delta_ns=row["median_delta_ns"], ratio=r["ratio"],
                                  losses=r["losses"], ties=r["ties"], wins=r["wins"])
                    targets.append(target)
            else:
                for key in ("numerator", "denominator"):
                    row.update({key+"_"+k: v for k, v in zip(("panel", "cache_mb", "measure"), r[key], strict=True)})
            for key in ("n", "ratio", "median", "best", "worst", "wins", "ties", "losses", "direction"):
                row[key] = r[key]
            row.update(omit_block_low=min(r["omit_block"]), omit_block_high=max(r["omit_block"]),
                       omit_cycle_low=min(r["omit_cycle"]), omit_cycle_high=max(r["omit_cycle"]))
            results.append(row)
            for block, (value, omit) in enumerate(zip(r["by_block"], r["omit_block"], strict=True)):
                cycle = block//4
                variations.append(dict(effect=effect, block=block, ratio=value, omit_block=omit,
                                       cycle=cycle, cycle_ratio=r["cycles"][cycle], omit_cycle=r["omit_cycle"][cycle]))
        summaries[family] = results
    p.check(len(variations) == 72*16, "omission coverage")
    summaries.update(sensitivity=variations, targets=targets)
    return summaries


def process_table(data):
    result = []
    for r in data["processes"]:
        row = {k: r[k] for k in ("panel", "cache_mb", "arm")}
        row.update({"open_ns_"+k: v for k, v in r["open_ns"].items()})
        row.update(elapsed_qps=r["elapsed_qps"], peak_rss_bytes=r["max_rss"])
        result.append(row)
    return result


def summary(data, rows):
    names = ["active", "heldout", "bypass"]
    label = {"prior": "Prior", "target": "Target", "repeat": "Repeat",
             "prior_target": "Prior + target", "all": "All three"}
    description = {"active": "Active · types4 then Feature7",
                   "heldout": "Held out · types4 then Feature3",
                   "bypass": "Bypass · types3 then Feature7"}
    lines = [
        "# All timing comparisons",
        "",
        "Every entry uses 16 complete pairs. FO requests the filter on the prior and OO disables it. "
        "Both turn it off for the first target and the repeat. A ratio above one means more ID time after F. "
        "The geometric mean uses paired ratios. The pooled ratio divides total FO time by total OO time.",
        "",
        "The median difference uses matched nanoseconds, converted to milliseconds. Losses count slower FO blocks. "
        "The omission range removes each block in turn. It is a sensitivity analysis. "
        "All individual comparisons appear in [pairs.tsv](pairs.tsv), including sums in the same temporal order.",
        "",
    ]
    for name in names:
        lines += ["## "+description[name], "",
                  "| MiB | Clock | FO/OO | Pooled | Median Δ ms | Slower | Ties | Omit one block |",
                  "|---:|---|---:|---:|---:|---:|---:|---:|"]
        cells = {(r["cache_mb"], r["measure"]): r for r in rows["contrasts"] if r["panel"] == name}
        for cap in p.CAPACITIES:
            for measure, title in label.items():
                r = cells[cap, measure]
                lines.append(f'| {cap} | {title} | {r["ratio"]:.5f} | {r["pooled"]:.5f} | '
                             f'{r["median_delta_ns"]/1e6:+.3f} | {r["losses"]} | {r["ties"]} | '
                             f'{r["omit_block_low"]:.4f}–{r["omit_block_high"]:.4f} |')
        lines.append("")
    lines += [
        "## Capacity interaction",
        "",
        "Within each block, divide FO/OO at 164 MiB by FO/OO at 162 MiB. "
        "Above one means increasing capacity made FO relatively costlier. "
        "The numerator and denominator use different workers. The active target is the primary comparison.",
        "",
        "| Panel | Clock | 164 / 162 | Above one | Ties | Range of block ratios | Omit one block |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for r in rows["crossings"]:
        lines.append(f'| {r["numerator_panel"]} | {label[r["numerator_measure"]]} | {r["ratio"]:.4f} | '
                     f'{r["losses"]} | {r["ties"]} | {r["best"]:.4f}–{r["worst"]:.4f} | '
                     f'{r["omit_block_low"]:.4f}–{r["omit_block_high"]:.4f} |')
    lines += [
        "", "## First-target controls", "",
        "Each row divides two first-target ratios in the same block. "
        "Adjacent-capacity comparisons use the same query panel. Cross-panel comparisons hold capacity fixed.",
        "",
        "| Numerator | Denominator | Ratio of ratios | Above one | Ties | Omit one block |",
        "|---|---|---:|---:|---:|---:|",
    ]
    for r in rows["controls"]:
        lines.append(f'| {r["numerator_panel"]} {r["numerator_cache_mb"]} | '
                     f'{r["denominator_panel"]} {r["denominator_cache_mb"]} | '
                     f'{r["ratio"]:.4f} | {r["losses"]} | {r["ties"]} | '
                     f'{r["omit_block_low"]:.4f}–{r["omit_block_high"]:.4f} |')
    lines += [
        "", "## Latency, throughput and memory", "",
        "Each row reports the first target over 16 processes. Nearest-rank p50 uses the eighth ordered time. "
        "Both p95 and p99 select the maximum here. Service QPS divides 16 calls by their summed ID seconds. "
        "Worker QPS covers all 48 calls including startup, answer export and teardown, excluding gaps between workers. "
        "Peak RSS is the largest wait4 reading in that cell.",
        "",
        "| Panel | MiB | Arm | p50 ms | p95 = p99 ms | Service QPS | Worker QPS | Peak RSS MiB |",
        "|---|---:|---|---:|---:|---:|---:|---:|",
    ]
    groups = {(w["panel"], w["cache_mb"], w["arm"]): w for w in data["processes"]}
    lookup = {(r["panel"], r["cache_mb"], r["arm"]): r for r in data["profiles"] if r["measure"] == "target"}
    for name in names:
        for cap in p.CAPACITIES:
            for arm in p.ARMS:
                r, w = lookup[name, cap, arm], groups[name, cap, arm]
                p.check(r["p95"] == r["p99"], "tail convention")
                lines.append(f'| {name} | {cap} | {arm} | {r["p50"]/1e6:.3f} | {r["p99"]/1e6:.3f} | '
                             f'{r["service_qps"]:.2f} | {w["elapsed_qps"]:.3f} | {w["max_rss"]/2**20:.2f} |')
    lines += [
        "",
        "[Profiles](profiles.tsv) covers every clock and arm. [Processes](processes.tsv) includes opening tails. "
        "[Effects](contrasts.tsv) includes separate estimates by first arm. "
        "[Sensitivity](sensitivity.tsv) gives all matched ratios, every block omission, four contiguous "
        "four-block means and four cycle omissions for the [effects](contrasts.tsv), "
        "[interactions](crossings.tsv) and [controls](controls.tsv). Join using the effect identifier. "
        "Repeated cycle values describe the same group of four blocks.",
        "",
        "[Return to the main comparison](README.md).",
    ]
    return ("\n".join(lines)+"\n").encode()


def outputs(data, items, calls, pairs, bodies):
    import chart
    import metrics

    routes, caches = traces(data, calls)
    summaries = vector_summaries(data, pairs)
    rows = dict(**summaries, diagnostics=metrics.diagnostic_pairs(calls), pairs=pairs,
                calls=checked_calls(calls, items), workers=workers(data, items),
                answers=oracle(calls, bodies), routes=routes, caches=caches, profiles=data["profiles"],
                processes=process_table(data), hypotheses=data["timing_hypotheses"])
    files = {k+".tsv": tsv(v) for k, v in rows.items()}
    files["RESULTS.md"] = summary(data, summaries)
    files["capacity.svg"] = chart.figure(data)
    return files
