"""Reproducible views of the released crossover data."""
import csv
import io
import math
from statistics import median

import protocol as p


def tsv(rows, fill=False):
    stream = io.StringIO()
    if rows:
        out = csv.DictWriter(stream, fieldnames=list(rows[0]), delimiter="\t", lineterminator="\n")
        out.writeheader()
        for row in rows:
            out.writerow({k: "-" if fill and v == "" else v for k, v in row.items()})
    return stream.getvalue().encode()


def clocks(plans, records, calls):
    jobs, workers = [], []
    for reg, report, _, _ in plans.values():
        jobs.extend(reg["jobs"])
        workers.extend(report["workers"])
    processes, timings = [], []
    for job, worker, data in zip(jobs, workers, records, strict=True):
        r = data["receipt"]
        line = dict(cache_mb=job["cache_mb"], slot=worker["slot"], phase=worker["phase"],
                    block=worker["block"], panel=worker["panel"], arm=worker["arm"])
        line.update(start_ns=r["start"], ready_ns=r["ready_ns"], end_ns=r["end"],
                    open_ns=worker["open_ns"], elapsed_ns=worker["elapsed_ns"], exit=r["exit"],
                    rss_bytes=r["rss"], user_us=r["user_us"], kernel_us=r["kernel_us"],
                    calls=len(r["calls"]), traced=int(job["trace"]), receipt=worker["receipt"])
        for label in ("before", "after"):
            for minute, load in zip((1, 5, 15), r["load_"+label], strict=True):
                line[f"load_{label}_{minute}m"] = load
        processes.append(line)
        for turn in r["calls"]:
            entry = calls[len(timings)]
            p.check(entry["slot"] == job["slot"] and entry["role"] == turn["role"] and
                    entry["cache_mb"] == job["cache_mb"], "clock ledger join")
            timings.append(dict(**entry, begin_ns=turn["begin"], end_ns=turn["end"],
                                frame_sha256=turn["sent"]))
    p.check(len(timings) == len(calls), "missing clock")
    return processes, timings


def unpack(rows):
    flat = []
    for row in rows:
        out = {}
        labels = ("panel", "measure", "denominator", "arm", "effect", "n", "ratio", "pooled",
                  "median", "losses", "ties", "best", "worst", "cycles", "omit_cycle", "by_block")
        keys = [k for k in labels if k in row]+sorted(set(row)-set(labels))
        for key in keys:
            value = row[key]
            if key == "denominator":
                out["control_panel"], out["control_measure"] = value
            elif isinstance(value, list):
                for i, x in enumerate(value):
                    out[f"{key}_{i}"] = x
            elif isinstance(value, dict):
                for suffix, x in sorted(value.items()):
                    out[f"{key}_{suffix}"] = x
            else:
                out[key] = value
        flat.append(out)
    return flat


def bivariate(primary):
    return {(row["panel"], row["measure"], row["effect"]): row for row in primary["contrasts"]}


def results(plans, pairs, counters):
    report = plans[256][1]
    effects = bivariate(report)
    lines = ["# Crossover results", "",
             "All times here use Rust IDs. Only 256 MiB workers without tracing receive timing credit. "
             "There are 16 complete launch blocks. Each has one worker for every panel and policy pair.", "",
             "## Earlier and current choices", "",
             "O means off and F requests the fence. The first letter changes the earlier query (A) and "
             "the second changes the target and its repeat (B). Each entry gives the geometric mean of "
             "16 within-block time ratios and the number above one in parentheses. A and B average the two "
             "corresponding simple effects on a log scale. Interaction is (FF × OO)/(FO × OF). The "
             "diagonal FF/OO changes both settings. In a time ratio, larger than one means slower. "
             "For the interaction it means one simple ratio exceeds another.", "",
             "| Panel | Clock | FO/OO | FF/OF | OF/OO | FF/FO | A | B | Interaction | FF/OO |",
             "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for panel in p.PANELS:
        names = {item["role"]: item["case"] for item in p.runs(panel, "OO")}
        if "prior" in names:
            names["prior_target"] = "sum"
        for measure, case in names.items():
            name = "prior + target" if measure == "prior_target" else f"{case} {measure}"
            group = [effects[panel, measure, effect] for effect in (
                "prior_if_off", "prior_if_fence", "current_after_off", "current_after_fence",
                "prior", "current", "interaction", "diagonal")]
            text = " | ".join(f'{d["ratio"]:.4f} ({d["losses"]})' for d in group)
            lines.append(f"| {panel} | {name} | {text} |")
    lines += ["", "In fresh, A is a sham label. The first letter changes no request bytes there. "
              "In bypass, types3 has no merge. The fixed initial feature7 in prewarm always requests off. "
              "Effects of a later choice on an earlier clock measure variation across workers. "
              "The repeat has already experienced B once. The sum excludes both the optional warm-up "
              "and the repeat. [All block values](pairs.tsv) and [all summaries](contrasts.tsv) retain extremes.",
              "", "## Absolute changes in the active panel", "",
              "Each column is the median of the 16 paired differences in milliseconds. Negative values "
              "mean time saved. Sums are formed inside each worker before differencing. This view adds "
              "absolute scales to the registered ratios.", "",
              "| Clock | FO − OO | FF − OF | OF − OO | FF − FO |",
              "|---|---:|---:|---:|---:|"]
    for name in ("prior", "target", "prior_target", "repeat"):
        group = [r for r in pairs if (r["panel"], r["measure"]) == ("active", name)]
        values = [median((r[x]-r[y])/1e6 for r in group)
                  for x, y in (("FO", "OO"), ("FF", "OF"), ("OF", "OO"), ("FF", "FO"))]
        lines.append("| "+name.replace("_", " + ")+" | "+" | ".join(f"{x:+.3f}" for x in values)+" |")
    worst = max((r for r in pairs if (r["panel"], r["measure"]) == ("active", "target")),
                key=lambda r: r["prior_if_off"])
    lines += ["", f'The largest active target FO/OO occurred in block {worst["block"]} (zero-based). '
              f'FO took {worst["FO"]/1e6:.3f} ms and OO took {worst["OO"]/1e6:.3f} ms, '
              f'a ratio of {worst["prior_if_off"]:.4f}. The same block contributes '
              f'{worst["current_after_fence"]:.4f} to FF/FO. Both values remain in every full estimate.',
              "", "## Sensitivity and controls", "",
              "The pooled column applies the same factorial formula to sums of the four cell clocks across "
              "blocks. The omission range drops each successive four-block cycle once. It is a sensitivity "
              "check, without a confidence interpretation. The last column divides the active target effect "
              "by the effect on that row within each block before taking the geometric mean. "
              "The [control ledger](controls.tsv) includes all 16 divisions for each comparison.", "",
              "| Panel and clock | Effect | Mean ratio | Pooled | Median | Min–max | Omit a cycle | Active / control |",
              "|---|---|---:|---:|---:|---:|---:|---:|"]
    for panel, measure in [(x, "target") for x in p.PANELS]+[("active", "repeat")]:
        for key, label in (("prior", "A"), ("current", "B")):
            row = effects[panel, measure, key]
            values = row["omit_cycle"]
            control = next((f'{item["ratio"]:.4f}' for item in report["controls"]
                            if item["denominator"] == [panel, measure] and item["effect"] == key), "—")
            lines.append(f'| {panel} {measure} | {label} | {row["ratio"]:.4f} | {row["pooled"]:.4f} '
                         f'| {row["median"]:.4f} | {row["best"]:.4f}–{row["worst"]:.4f} | '
                         f'{min(values):.4f}–{max(values):.4f} | {control} |')
    lines += ["", "## Process and target profiles", "",
              "Nearest-rank p95 and p99 both equal the maximum for 16 observations. Times are milliseconds. "
              "Target QPS uses only the 16 target clocks. Worker QPS includes every assigned query, including "
              "prewarm where present, with startup, transport and teardown time. RSS is the largest process "
              "high-water mark in MiB. CPU sums user and kernel time across the 16 workers, in seconds. "
              "See [all clock profiles](profiles.tsv), [process groups](processes.tsv) and "
              "[individual workers](workers.tsv).", "",
              "| Panel | Arm | Target p50 | Target p95/p99 | Target QPS | Open p50 | Open p95/p99 | Worker QPS | Max RSS | CPU s |",
              "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for proc in report["processes"]:
        panel, arm = proc["panel"], proc["arm"]
        target = next(r for r in report["profiles"] if (r["panel"], r["arm"], r["measure"]) ==
                      (panel, arm, "target"))
        cpu = sum(w["user_us"]+w["kernel_us"] for w in report["workers"]
                  if (w["panel"], w["arm"], w["phase"]) == (panel, arm, "timed"))
        lines.append(f'| {panel} | {arm} | {target["p50"]/1e6:.3f} | {target["p99"]/1e6:.3f} | '
                     f'{target["service_qps"]:.2f} | {proc["open_ns"]["p50"]/1e6:.3f} | '
                     f'{proc["open_ns"]["p99"]/1e6:.3f} | {proc["elapsed_qps"]:.3f} | '
                     f'{proc["max_rss"]/2**20:.2f} | {cpu/1e6:.3f} |')
    lines += ["", "## Separate PSO diagnostics", "",
              "Both sweeps produced the same four-cell PSO counts for every row. Holding A fixed and "
              "changing B left every measured PSO counter unchanged. The table displays OO and FO misses "
              "and FO minus OO differences in process-level counters. The [complete ledger](counters.tsv) "
              "keeps both sweeps and all cells. A cache hit and a logical block visit count different events. "
              "The read and byte counters do not establish physical device traffic.", "",
              "| MiB | Panel | Clock | OO misses | FO misses | Δ misses | Δ reads | Δ bytes | Δ evictions |",
              "|---:|---|---|---:|---:|---:|---:|---:|---:|"]
    p.check(all(not row["differs_from_other_sweep"] and row["OO"] == row["OF"]
                and row["FO"] == row["FF"] for row in counters), "PSO stability statement")
    lookup = {(r["cache_mb"],r["panel"],r["role"],r["metric"]): r for r in counters
              if r["phase"] == "before"}
    for cap in (128, 256, 384):
        for panel, clock in (("active", "prior"), ("active", "target"), ("active", "prior_target"),
                             ("prewarm", "target"), ("bypass", "target"), ("fresh", "target")):
            group = [lookup[cap, panel, clock, "pso_"+k] for k in ("misses","reads","bytes","evictions")]
            values = [group[0]["OO"], group[0]["FO"]]+[r["prior_if_off"] for r in group]
            lines.append(f'| {cap} | {panel} | {clock.replace("_", " + ")} | '+
                         " | ".join(f"{v:,}" for v in values)+" |")
    lines += ["", "The 128 and 384 MiB runs have no credited timing calls. The repeated counter observations "
              "cover these process histories only. No diagnostic is a matched trace of a timed request.",
              "", "## Completeness", "",
              "| MiB | Workers | Timed | Traced | Exact answers | Timeouts | Other failures | Elapsed s |",
              "|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for cap, (_, study, _, _) in plans.items():
        n = study["responses"]["ok"]
        traced = sum(len(r["calls"]) for r in study["routes"])
        lines.append(f'| {cap} | {len(study["workers"])} | {n-traced} | {traced} | {n} | 0 | 0 | '
                     f'{study["elapsed_ns"]/1e9:.3f} |')
    lines += ["", "No worker restarted, no assigned call was omitted and no correctness or trace check failed. "
              "The [call ledger](calls.tsv) includes raw diagnostic times with no timing credit. "
              "Every observed slowdown remains in the estimates."]
    return ("\n".join(lines)+"\n").encode()


def chart(primary, pairs):
    """One log-ratio axis for both assigned factors. Every measured block is plotted."""
    effects = bivariate(primary)
    groups = [
        ("prior", 144, [
            ("active", "prior", "types4"),
            ("active", "target", "Next feature7"),
            ("active", "prior_target", "Sum of the two"),
            ("active", "repeat", "Repeated feature7"),
            ("prewarm", "target", "Next feature7, prewarmed"),
            ("bypass", "target", "After types3, no merge"),
            ("fresh", "target", "Fresh open, sham label"),
        ]),
        ("current", 492, [
            ("active", "target", "Next feature7"),
            ("prewarm", "target", "Next feature7, prewarmed"),
            ("bypass", "target", "After types3, no merge"),
            ("fresh", "target", "Fresh open"),
        ]),
    ]
    svg = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1120 724" width="1120" height="724" '
        'role="img" aria-labelledby="title details">',
        '<title id="title">ID time ratios when changing the earlier or current policy</title>',
        '<desc id="details">Fence versus off. With a 256 MiB cache target, changing the earlier policy '
        'gives a ratio of 0.9671 for types4, 1.3453 for the next feature7 and 0.9880 for the sum. '
        'Changing the current policy gives 0.9963 for that feature7. Dots show all sixteen blocks.</desc>',
        '<rect width="1120" height="724" fill="#ffffff"/>',
        '<g font-family="Arial, Helvetica, sans-serif" font-size="16" fill="#172b3e">',
    ]
    def x(ratio):
        p.check(.70 <= ratio <= 2.05, "ratio outside figure")
        return 306+598*math.log(ratio/.70)/math.log(2.05/.70)
    def text(u, v, name, size=16, weight=400, align="start", color="#172b3e"):
        svg.append(f'<text x="{u:.2f}" y="{v}" text-anchor="{align}" font-size="{size}" '
                   f'font-weight="{weight}" fill="{color}">{name}</text>')
    def diamond(u, v):
        svg.append(f'<path d="M {u:.2f} {v-8} l 8 8 -8 8 -8 -8 z" stroke="white" '
                   'stroke-width="1.6" fill="#173d61"/>')
    text(28, 38, "ID time when the earlier or current policy changes", 26, 700)
    text(28, 67, "Fence / off   ·   256 MiB cache target   ·   logarithmic scale", 16, color="#46596a")
    svg.append('<circle cx="771" cy="61" r="4" fill="#8099ad"/>')
    text(783, 67, "16 blocks")
    diamond(910, 61)
    text(925, 67, "Geometric mean")
    text(28, 107, "A · Earlier policy", 18, 700)
    text(28, 451, "B · Current policy", 18, 700)
    text(991, 107, "Ratio", 16, 700, "end")
    text(1090, 107, "Above 1", 16, 700, "end")
    for y in (118, 422, 464, 644, 679):
        svg.append(f'<path d="M 28 {y} H 1092" stroke="#ccd6df"/>')
    for tick in (.7, .8, .9, 1, 1.2, 1.4, 1.6, 1.8, 2):
        u = x(tick)
        color = "#48627a" if tick == 1 else "#dee4ea"
        svg.append(f'<path d="M {u:.2f} 118 V 422 M {u:.2f} 464 V 644" stroke="{color}"/>')
        for y in (107, 668):
            text(u, y, str(tick), 15, 700 if tick == 1 else 400, "middle", "#415769")
    for factor, first, rows in groups:
        for i, (panel, clock, label) in enumerate(rows):
            y = first+42*i
            text(28, y+5, label, 17)
            obs = effects[panel, clock, factor]
            series = [row[factor] for row in pairs if (row["panel"],row["measure"]) == (panel,clock)]
            p.check(len(series) == 16, "missing block")
            for block, ratio in enumerate(series):
                jitter = ((7*block) % 16 - 7.5)*1.5
                svg.append(f'<circle cx="{x(ratio):.2f}" cy="{y+jitter:.2f}" r="3.3" '
                           f'fill="#7893a8" fill-opacity="0.75"><title>Block {block}, '
                           f'ratio {ratio:.5f}</title></circle>')
            diamond(x(obs["ratio"]), y)
            text(991, y+5, f'{obs["ratio"]:.4f}', 17, 700, "end")
            text(1090, y+5, f'{obs["losses"]} / 16', 16, 400, "end")
    text(28, 707, "Below 1 means less time. Above 1 means more time. Each block has equal weight.", 16,
         color="#46596a")
    return ("\n".join(svg+["</g>", "</svg>"])+"\n").encode()


def outputs(plans, rows, calls, pairs, counters):
    report = plans[256][1]
    workers, timings = clocks(plans, rows, calls)
    result = {"workers.tsv": tsv(workers), "calls.tsv": tsv(timings, fill=True),
              "pairs.tsv": tsv(pairs), "counters.tsv": tsv(counters)}
    for name in ("contrasts", "controls", "profiles", "processes"):
        result[name+".tsv"] = tsv(unpack(report[name]))
    result["RESULTS.md"] = results(plans, pairs, counters)
    result["transfer.svg"] = chart(report, pairs)
    return result
