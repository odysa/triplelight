#!/usr/bin/env python3
"""Render paired subgroup clocks and every disposition from an already verified report."""
import argparse
from pathlib import Path
import sys

from corpus_pack import digest, encoded, parse, require


def table(columns, rows):
    def line(cells):
        return "| " + " | ".join(map(str, cells)) + " |"
    return [line(columns), line(["---"] * len(columns)), *(line(r) for r in rows), ""]


def policy(job):
    for arm, a in job["arms"].items():
        wall = job["exposure"]["arms"][arm]
        n = a["statuses"].get("ok", 0)
        require(n == a["hdt_matches"] and sum(a["statuses"].values()) == a["attempts"], "unverified disposition")
        failures = [f"{k} {v}" for k, v in a["statuses"].items() if k != "ok"]
        yield (arm, f"{n}/{a['attempts']}", ", ".join(failures) or "—", a["hdt_count_only"],
               f"{a['starts']}/{wall['restarts']}", a["oom_kills"], f"{a['peak_cgroup_bytes']/2**20:.1f}",
               wall["read_bytes"] if wall["read_bytes"] is not None else "?", f"{wall['wall_ns']/1e9:.3f}")


def diagnostic(job):
    for arm, stats in job["arms"].items():
        w = stats.get("work")
        if w and w["batches"]:
            reference = w.get("oracle", {})
            ratio = reference["aggregate_ratio"] if reference.get("complete") else None
            yield (arm, w["batches"], len(w["fallback"]), w["rows"], w["pairs"], w["events"], w["edges"],
                   w["seeks"], w["rounds"], f"{w['scheduler_ns']/1e6:.3f}", f"{w['probe_ns']/1e6:.3f}",
                   f"{w['peak_bytes']/2**20:.3f}", ratio if ratio is not None else "—")


def bounds(items):
    values = [x["ratio_ppm"] for x in items]
    return f"{min(values)/1e6:.6f}–{max(values)/1e6:.6f}" if values else "—"


def clocks(pair):
    for name, arm in pair["timing"]["arms"].items():
        ns = arm["typed_clock"]
        if ns["n"]:
            yield (name, ns["n"], *(f"{ns[x+'_ns']/1e6:.3f}" for x in ("p50", "p95", "p99")),
                   f"{arm['typed_exchange_per_s']:.4f}")


def outcomes(pairs):
    for name, pair in pairs.items():
        times = pair["assigned_wall"]
        histories = sum(map(len, times["changed_history"].values()))
        transitions = [f"{k.replace('->', '→')} {v['n']} ({v['delta_ns']/1e9:+.4f})"
                       for k, v in times["by_status"].items()]
        yield (name, f"{times['delta_ns']/1e9:+.4f}", histories, ", ".join(transitions))


def suffix(w):
    for side, pieces in w["strict_advantage_ns"]["startup"].items():
        if pieces and pieces[-1][1] == w["horizon_ns"]:
            return f"{side} from {pieces[-1][0]:,}"
    return "—"


def waits(pairs):
    for name, pair in pairs.items():
        w = pair["restricted_wait"]
        intervals = [f"[{a/1e9:+.4f}, {b/1e9:+.4f}]" for a, b in w["interval_ns"].values()]
        yield (name, w["arms"]["control"]["n"], w["horizon_ns"]//10**9, f"{w['delta_ns']/1e9:+.4f}", *intervals, suffix(w))


def effects(pairs):
    for name, pair in pairs.items():
        t = pair["timing"]
        a = t["arms"][pair["treatment"]]
        ratio = ", ".join(f"{x:.4f}" for x in a["paired_geometric_mean_by_block"])
        blocks = pair["sensitivity"] or []
        launch = bounds(x for b in blocks for x in b["launches"])
        leave = bounds(x for b in blocks for x in b["omit_one_query"].values())
        losses = [f"{k} ({a['paired'][k]['delta_ns']/1e6:+.3f})" for k in a["losses"]]
        yield (name, len(t["common"]), ratio or "—", launch, leave, ", ".join(losses) or "—")


def panels(tag, job):
    e = job["exposure"]
    yield f"## {tag}"
    yield ""
    yield (f"{job['attempts']} slots over {job['elapsed_s']} s, {job['submitted_per_s']:.4f} attempts/s, "
           f"{job['typed_per_s']:.4f} typed/s, {e['starts']} starts. "
           f"Time outside requests was {e['outside_attempts_ns']/1e9:.3f} s (±1 s).")
    yield ""
    yield from table(["Arm", "HDT / slots", "Failures", "Count only", "Starts / restarts", "OOM kills",
                      "Peak MiB", "Read B", "Wall s"], policy(job))
    work = list(diagnostic(job))
    if work:
        yield from table(["Arm", "Eligible", "Fallback", "Demands", "Pairs", "Events", "Edges", "Seeks", "Rounds",
                          "Scheduler ms", "Probe ms", "CRJ peak MiB", "Events/OPT"], work)
    pairs = {k: v for k, v in job["pairs"].items() if "timing" in v}
    if not pairs:
        return
    yield from table(["Control/treatment", "Common IDs", "Block ratios", "One launch", "Drop one ID", "Losses (ms)"],
                     effects(pairs))
    yield from table(["Control/treatment", "Δ s", "Changed history", "Status transitions, count (Δ s)"],
                     outcomes(pairs))
    yield from table(["Control/treatment", "Slots", "Horizon s", "Wait Δ s", "With restarts s", "All starts s",
                      "Advantage through horizon from ns"],
                     waits(pairs))
    rows = ((name, *row) for name, pair in pairs.items() for row in clocks(pair))
    yield from table(["Pair", "Arm", "Calls", "p50 ms", "p95 ms", "p99 ms", "Exchange/s"], rows)


def interface_counts(phases):
    for phase, pairs in phases.items():
        for name, row in pairs.items():
            transitions = [f"{k.replace('->', '→')} {n}" for k, n in row["ids_to_http"].items()]
            yield (phase, name, row["pairs"], row["same_typed"], row["matched_rows"],
                   len(row["changes"]), ", ".join(transitions))


def render(raw):
    report = parse(raw)
    require(encoded(report) == raw and not report["pending"] and not report["issues"]
            and not report.get("preceding_sweeps_pending"), "incomplete or inconsistent summary")
    jobs = report["campaigns"]
    require(jobs and jobs.keys() == report["packs_sha256"].keys(), "missing jobs")
    lines = [
        "# WDBench subgroup tables", "",
        f"Source [verified report](summary.json) with SHA-256 `{digest(raw)}`.", "",
        "HDT counts complete typed answers. Count-only observations remain failures. "
        "Peaks are maxima over cgroup lifetimes. Read B sums measured request deltas, "
        "with ? for missing samples. Wall s includes all requests, including failures. "
        "Outer rates include initialization, restarts, checking and teardown.", "",
        "Diagnostic traversal totals include every eligible batch, even on a failed query. Each batch counts "
        "its own distinct pairs. Peak CRJ bytes are tracked reservations. Scheduler time is the instrumented "
        "interval after subtracting probe time. Other producers have different meters. An absent traversal "
        "row means no eligible batch was observed. Only a full prefix match can report Events/OPT.", "",
        "Each timed pair uses only IDs with all calls complete on both arms. Nearest-rank percentiles "
        "use the embedded ID clock or HTTP exchange clock. Exchange/s uses those same calls "
        "and their request wall times. Ratios divide control by treatment, so values above one "
        "favor treatment. Ranges span all choices in both blocks, keeping one whole launch per "
        "arm or dropping one common query. They measure sensitivity. Losses list slower treatment "
        "medians in milliseconds. A dash indicates an empty set or an undefined ratio.", "",
        "The transition table retains every assigned slot in each comparison. Δ is treatment "
        "minus control request wall time in seconds. Changed history counts differing process "
        "generations or request positions. The report retains exact nanoseconds and all IDs.", "",
        "Wait Δ sums restricted waits, charging each failed slot the entire horizon. "
        "The two intervals allow the shared unmeasured job time to fall on restart recipients "
        "or on any first request. These are allocation bounds. The final column gives the earliest integer "
        "deadline from which one arm wins strictly for all longer deadlines through the horizon, under every "
        "allocation to first requests. A dash means the full horizon has no such winner. The report keeps "
        "earlier intervals of advantage for either arm.", "",
    ]
    if report.get("interfaces"):
        lines.extend(["## Matching embedded and HTTP slots", "",
                      "Only corresponding assignments are paired. A typed match requires both bags to match "
                      "the independent result. The row sum counts repetitions. Status transitions run "
                      "from embedded IDs to HTTP. Each interface retains its own timing denominator.", ""])
        lines.extend(table(["Phase", "Arm", "Pairs", "Typed matches", "Rows", "Changed", "Transitions"],
                           interface_counts(report["interfaces"])))
    for tag in sorted(jobs, key=lambda k: jobs[k]["utc_seconds"]["started"]):
        lines.extend(panels(tag, jobs[tag]))
    return "\n".join(lines).encode()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("summary", type=Path)
    parser.add_argument("--verify", type=Path)
    args = parser.parse_args()
    output = render(args.summary.read_bytes())
    if args.verify:
        require(args.verify.read_bytes() == output, "table drift")
    else:
        sys.stdout.buffer.write(output)


if __name__ == "__main__":
    main()
