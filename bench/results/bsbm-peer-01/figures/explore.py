"""Regenerate the two Explore charts separately, after the evidence release's own replay."""
import argparse
from collections import Counter
import csv
from dataclasses import dataclass
from fractions import Fraction
from html import escape
import io
import json
import math
from pathlib import Path

TL, OX = "TripleLight", "Oxigraph"
ROSTER = [(1, 1, TL), (1, 2, OX), (2, 1, OX), (2, 2, TL)]
LABELS = tuple(f"q{i:03d}" for i in (*range(1, 17), 19, 22, 23, 24))
SUITES = {"Explore": LABELS, "Shapes": ("Q1", "Q3", "Q4")}
PHASES = ("first", "warm", "sum_6")
CLOSED = {"completed", "wrong", "invalid", "count_disagreement"}
OTHER = {"error", "format_error", "oom", "unpaired_export", "blocked", "timeout"}


def need(ok, why):
    if not ok:
        raise ValueError(why)


def read(path):
    need(path.is_file() and not path.is_symlink() and path.stat().st_size < 2 << 20, "expected release file")
    return path.read_bytes()


def read_csv(path):
    rows = csv.DictReader(io.StringIO(read(path).decode("ascii")))
    need(rows.fieldnames and len(set(rows.fieldnames)) == len(rows.fieldnames), "bad header")
    return list(rows)


def fields_match(row, **fields):
    return all(row[k] == ("" if v is None else str(v)) for k, v in fields.items())


@dataclass(frozen=True)
class Start:
    healthy: bool
    probes: int
    gates: int
    matched: int
    rss: int | None


@dataclass(frozen=True)
class Panel:
    mode: str
    starts: dict
    ratios: dict
    qualified: set
    latency: dict
    outcomes: Counter


def start_info(run, summary, calls, http):
    probes = run["probes"]
    passes = sum(p["status"] == "completed" for p in probes)
    need(len(probes) == (1 if http else 2), "count probes")
    required = ["build", "verify"] if run["engine"] == TL else ["load", "optimize"]
    if not http:
        required.extend(("probe", "owned"))
    stages = run["stages"]
    keys = [s["action"] for s in stages]
    need(keys and keys == required[:len(keys)], "lifecycle stages")
    healthy = (run["image_status"] == "ok" and passes == len(probes) and keys == required
               and all(s["status"] == "ok" and s["return_code"] == 0 for s in stages))
    sampled = run["http_sampled_max_rss_bytes"]
    owner = stages[-1] if keys[-1] == "owned" else {}
    peak = owner.get("peak_rss_bytes")
    need((sampled is not None) == http and (run["ready_ns"] is not None) == http, "crossed clocks")
    rss = sampled if http else peak
    need((rss is None and not healthy) or (type(rss) is int and rss >= int(healthy)), "missing RSS")
    matched = sum(c["status"] == "completed" for c in calls)
    need(fields_match(summary, gate_matches=passes, gate_calls=len(probes), server_or_owner_ok=int(healthy),
                      matched=matched, attempts=len(calls), http_sampled_max_rss_bytes=sampled,
                      owner_peak_rss_bytes=peak, owner_process_ns=owner.get("elapsed_ns"),
                      query_elapsed_ns=sum(int(c["elapsed_ns"] or 0) for c in calls)), "lifecycle disagreement")
    return Start(healthy, passes, len(probes), matched, rss)


def warm(group, field):
    ordered = sorted(int(r[field]) for r in group[2:])
    return Fraction(ordered[1] + ordered[2], 2)


def pair_ratios(row, accepted, two, http):
    need(fields_match(row, strict_label=int(accepted), scheduled=12), "pair eligibility")
    durations = []
    for engine, group in zip(("tl", "ox"), two, strict=True):
        matches = sum(c["status"] == "completed" for c in group)
        need(int(row[engine + "_matches"]) == matches, "per-start matches")
        elapsed = [int(r["elapsed_ns"]) for r in group] if accepted else []
        times = (elapsed[0], warm(group, "elapsed_ns"), sum(elapsed)) if accepted else (None,) * 3
        estimates = dict(zip(PHASES, times, strict=True))
        if not http:
            estimates["drop"] = warm(group, "drop_ns") if accepted else None
        for phase, t in estimates.items():
            field = row[engine + "_" + phase + "_ns"]
            need(field == "" if t is None else Fraction(field) == t, "paired duration")
        durations.append(times)
    ratios = []
    for phase, a, b in zip(PHASES, *durations, strict=True):
        value = Fraction(b, a) if a and b else None
        published = row[("" if phase == "warm" else phase + "_") + "ox_over_tl"]
        need(published == "" if value is None else float(value) == float(published), "paired ratio")
        ratios.append(value)
    return tuple(ratios)


def check_clock(call, http):
    status = call["status"]
    need(status in CLOSED | OTHER, "unknown grade")
    if http:
        expected = "wrong" if call["engine"] == OX and call["label"] == "Q3" else "completed"
        need(status == expected and not call["drop_ns"] and int(call["response_bytes"]) > 0
             and int(call["elapsed_ns"]) > 0, "HTTP coverage or clock")
    else:
        need(not call["response_bytes"], "HTTP field on owned results")
        for k in ("elapsed_ns", "drop_ns", "rows"):
            need((call[k].isdecimal() if status in CLOSED else call[k] == ""), "owned export or clock")


def pooled(attempts, phases, qualified):
    """Nearest ranks on individual calls, distinct from the per-label median used in ratios."""
    values = {}
    for engine in (TL, OX):
        for phase, indices in (("first", (0,)), ("warm", (2, 3, 4, 5))):
            xs = sorted(int(r["elapsed_ns"]) for r in attempts if r["label"] in qualified
                        and r["engine"] == engine and int(r["ordinal"]) in indices)
            n = len(xs)
            p50, p95 = (xs[(n * p + 99) // 100 - 1] if xs else None for p in (50, 95))
            matches = [r for r in phases if fields_match(r, suite="Explore", engine=engine,
                                                          phase=phase, cohort="strict_common")]
            need(n == len(qualified) * 2 * len(indices) and len(matches) == 1 and
                 fields_match(matches[0], selected=n, matched=n, scheduled=40 * len(indices),
                              matched_p50_ns=p50, matched_p95_ns=p95), "pooled latency")
            values[engine, phase] = (n, p50, p95)
    return values


def panel(mode, header, attempts, lifecycle, pairs, phases):
    need(header["interface"] == mode and mode in ("HTTP", "Owned"), "wrong interface")
    http = mode == "HTTP"
    suites = SUITES if http else {"Explore": LABELS}
    roster = [(s, *job) for s in suites for job in ROSTER]
    starts, groups = {}, {}
    cursor = 0
    for job, run, record in zip(roster, header["runs"], lifecycle, strict=True):
        suite, pair, pos, engine = job
        identity = dict(suite=suite, pair=pair, position=pos, engine=engine)
        need(all(run[k] == v for k, v in identity.items()) and fields_match(record, **identity), "start order")
        begin = cursor
        for turn in (1, 2):
            for label in suites[suite]:
                for ordinal in range((turn - 1) * 3, turn * 3):
                    need(cursor < len(attempts), "missing call")
                    call = attempts[cursor]
                    cursor += 1
                    expected = identity | {"label": label, "pass": turn, "ordinal": ordinal}
                    need(fields_match(call, **expected), "call order")
                    check_clock(call, http)
                    groups.setdefault((suite, label, pair, engine), []).append(call)
        starts[suite, pair, engine] = start_info(run, record, attempts[begin:cursor], http)
    need(cursor == len(attempts), "extra calls")
    keys = [(suite, label, pair) for suite in suites for label in suites[suite] for pair in (1, 2)]
    ratios, qualified = {}, set()
    for (suite, label, pair), row in zip(keys, pairs, strict=True):
        need(fields_match(row, suite=suite, label=label, pair=pair), "label order")
        accepted = all(starts[suite, p, e].healthy and
                       all(c["status"] == "completed" for c in groups[suite, label, p, e])
                       for p, _, e in ROSTER)
        times = pair_ratios(row, accepted, [groups[suite, label, pair, e] for e in (TL, OX)], http)
        if suite == "Explore":
            ratios[pair, label] = times
            if accepted:
                qualified.add(label)
    runs = {(p, e): starts["Explore", p, e] for p, _, e in ROSTER}
    outcomes = Counter(c["status"] for c in attempts if c["suite"] == "Explore")
    return Panel(mode, runs, ratios, qualified, pooled(attempts, phases, qualified), outcomes)


def collect(source, mode):
    """Only data files are read. Run the numerical release's own verifier first."""
    return panel(mode, json.loads(read(source / "sessions.json")),
                 *(read_csv(source / (name + ".csv")) for name in ("attempts", "lifecycle", "pairs", "phases")))


INK, MUTED = "#142e42", "#425a6d"
TL_INK, OX_INK = "#00635c", "#963600"


def display(value):
    if value is None:
        return "—"
    x = float(value)
    if x < 0.01:
        return "<0.01"
    if x >= 10000:
        return f"{x:.0e}"
    rounded = f"{x:.2f}" if x < 100 else f"{x:.1f}" if x < 1000 else f"{x:.0f}"
    if rounded == "1.00" and value != 1:
        return "<1.00" if value < 1 else ">1.00"
    return rounded


def count_wins(ratios, phase):
    def wins(r):
        if r is None:
            return "absent"
        return TL if r > 1 else OX if r < 1 else "equal"

    return Counter(wins(triple[phase]) for triple in ratios.values())


def scale(ratios):
    xs = [math.log2(v) for triple in ratios.values() for v in triple[:2] if v is not None]
    lo, hi = math.floor(min(xs + [-2])), math.ceil(max(xs + [2]))
    step = max(1, math.ceil((hi - lo) / 5))
    ticks = [i for i in range(lo, hi + 1) if i % step == 0]
    return lo, hi, ticks


def ms(ns):
    if ns is None:
        return "—"
    if 0 < ns < 1000:
        return "<0.001"
    return f"{ns / 1_000_000:,.3f}"


def draw(data):
    http = data.mode == "HTTP"
    starts, ratios, qualified = data.starts, data.ratios, data.qualified
    title = "BSBM Explore · Loopback HTTP" if http else "BSBM Explore · Rust-owned results"
    wins = [count_wins(ratios, i) for i in range(3)]
    phases = ("First call", "Warm median", "Sum of six calls")
    summary = ". ".join(f"{p}, {w[OX]} lower for Oxigraph, {w[TL]} for TripleLight, "
                        f"{w['equal']} tied and {w['absent']} missing"
                        for p, w in zip(phases, wins, strict=True))
    rss_name = "Highest sampled server RSS" if http else "Owner peak RSS"
    comparisons = [(starts[p, TL].rss, starts[p, OX].rss) for p in (1, 2)]
    if any(not run.healthy or run.rss is None for run in starts.values()):
        rss_result = "Incomplete starts preclude an RSS comparison"
    elif all(a > b for a, b in comparisons):
        rss_result = "Oxigraph had lower RSS in both pairs"
    elif all(a < b for a, b in comparisons):
        rss_result = "TripleLight had lower RSS in both pairs"
    else:
        rss_result = "RSS comparisons differed or tied"
    if http:
        note = ("HTTP spans loopback POST through JSON response close. Server RSS samples after "
                "three-call groups can miss peaks.")
        status = ("Shapes is separate. All 12 Oxigraph Q3 calls failed lexical checks, "
                  "so Q3 is excluded from paired timing.")
    else:
        note = ("Embedded Rust time includes parsing and materializing owned rows. Peak RSS spans "
                "opening, queries, exports and teardown.")
        status = ("A separate worker checks the count twice per start. Export and result destruction "
                  "fall outside the query timer.")
    memory = ", ".join(f"pair {p} {engine} {r.rss / 2**20:.1f} MiB" for (p, engine), r in starts.items()
                       if r.rss is not None)
    rule = ("Each ratio requires four healthy starts, 24 exact Jena ARQ matches for the label "
            "and positive times. A dash means unavailable.")
    sequence_note = ("First means call one per label in each process. Earlier requests and count checks may "
                     "have warmed the cache.")
    counts = data.outcomes
    rejected = counts["wrong"] + counts["invalid"] + counts["count_disagreement"]
    errors = counts["error"] + counts["oom"] + counts["format_error"]
    coverage = (f"Explore    ·    {counts['completed']} matched    ·    {rejected} rejected    ·    "
                f"{counts['timeout']} timed out    ·    {counts['blocked']} blocked    ·    "
                f"{counts['unpaired_export']} unpaired exports    ·    {errors} other errors")
    latency = ". ".join(f"{e} {phase}, {n} qualified calls, p50 {ms(low)} and p95 {ms(high)} ms"
                        for (e, phase), (n, low, high) in data.latency.items())
    desc = (f"Oxigraph divided by TripleLight. {len(qualified)} of 20 labels qualified. "
            f"Warm uses the median of calls three through six per label and start. {rule} {summary}. "
            f"{coverage}. {latency}. {rss_name} in Explore, {memory or 'unavailable'}. "
            f"{note} {sequence_note} {status}")
    svg = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="1160" height="1180" viewBox="0 0 1160 1180"'
        ' role="img" aria-labelledby="title description">',
        f'<title id="title">{escape(title)}</title><desc id="description">{escape(desc)}</desc>',
        '<g font-family="Arial, Helvetica, sans-serif">',
    ]
    emit = svg.append

    def box(x, y, w, h, color, radius=0):
        emit(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{radius}" fill="{color}"/>')

    def text(x, y, string, size=16, color=INK, weight=400, anchor="start"):
        emit(f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" font-weight="{weight}" '
             f'text-anchor="{anchor}">{escape(str(string))}</text>')

    def marker(x, y, warm):
        if warm:
            emit(f'<path d="M{x} {y-5}l5 5 -5 5 -5 -5z" fill="{INK}"/>')
        else:
            emit(f'<circle cx="{x}" cy="{y}" r="4.75" stroke="{INK}" stroke-width="1.75" fill="white"/>')

    box(0, 0, 1160, 1180, "white")
    text(28, 43, title, 31, INK, 700)
    text(1132, 41, f"{len(qualified)}/20 captured SELECTs qualified · 480 scheduled calls", 17, MUTED, 600, "end")
    text(28, 77, "Time ratio   ·   Oxigraph / TripleLight", 18, INK, 700)
    text(393, 77, "Below 1 favors Oxigraph", 17, OX_INK, 700)
    text(661, 77, "Above 1 favors TripleLight", 17, TL_INK, 700)
    text(1132, 77, "1 = equal time", 16, MUTED, 400, "end")
    for i, (name, scores) in enumerate(zip(phases, wins, strict=True)):
        x = 28 + 373 * i
        box(x, 99, 358, 75, INK, 9)
        text(x + 15, 126, name, 18, "white", 700)
        text(x + 342, 126, f"{40-scores['absent']}/40 ratios", 15, "#c2d6e8", 400, "end")
        text(x + 15, 156, f"Oxigraph {scores[OX]}", 17, "#ffd1a8", 700)
        text(x + 141, 156, f"TripleLight {scores[TL]}", 17, "#86ead7", 700)
        text(x + 341, 156, f"Ties {scores['equal']}", 15, "white", 400, "end")
    marker(34, 201, False)
    text(48, 206, "First call per label", 16)
    marker(225, 201, True)
    text(239, 206, "Warm median of calls 3–6", 16)
    legend = "Counts show which engine took less time per label and pair."
    if not all(run.healthy for run in starts.values()):
        legend = "A failed start excludes both pairs. The tables retain all starts."
    text(491, 206, legend, 16, MUTED)
    lo, hi, ticks = scale(ratios)
    row_top, step = 278, 23
    end = row_top + step * len(LABELS)
    text(29, 264, "Label", 16, MUTED, 700)
    for i, label in enumerate(LABELS):
        y = row_top + step * i
        if i % 2:
            box(28, y, 1104, step, "#f2f6f9")
        text(32, y + 17, label, 16, INK, 600)
    for pair, x in ((1, 101), (2, 633)):
        def axis(log_value):
            return round(x + (log_value - lo) * 268 / (hi - lo), 2)

        def point(value):
            return axis(math.log2(value))

        order = (TL, OX) if pair == 1 else (OX, TL)
        text(x, 238, f"Pair {pair} · {order[0]} then {order[1]}", 18, INK, 700)
        text(x + 487, 238, "Log scale", 15, MUTED, 400, "end")
        box(x - 5, row_top, axis(0) - x + 5, step * len(LABELS), "#fff2e7")
        box(axis(0), row_top, x + 273 - axis(0), step * len(LABELS), "#e4f5f0")
        for i in ticks:
            a = axis(i)
            text(a, 264, f"{2**i:g}", 14, INK, 700 if not i else 400, "middle")
            box(a - 0.7, row_top, 1.4 if not i else 1, end - row_top, "#586e80" if not i else "#c3d2d6")
        columns = (x + 344, x + 414, x + 487)
        for cx, label in zip(columns, ("First", "Warm", "All six"), strict=True):
            text(cx, 264, label, 16, MUTED, 700, "end")
        for i, label in enumerate(LABELS):
            y = row_top + step * i + 11
            row = ratios[pair, label]
            tip = ", ".join(f"{p} {display(v)}" for p, v in zip(phases, row, strict=True))
            emit(f'<g><title>{escape(f"{label}, pair {pair}. {tip}")}</title>')
            offset = 0
            if row[0] and row[1]:
                a, b = point(row[0]), point(row[1])
                # Separate nearly coincident symbols vertically without changing either ratio.
                offset = 5 if abs(a - b) < 11 else 0
                emit(f'<path d="M{a} {y-offset}L{b} {y+offset}" stroke="#5e7482" stroke-width="1.7"/>')
            for index, value in enumerate(row[:2]):
                if value:
                    marker(point(value), y + (offset if index else -offset), index == 1)
            for value, cx in zip(row, columns, strict=True):
                color = MUTED if value is None or value == 1 else TL_INK if value > 1 else OX_INK
                text(cx, y + 6, display(value), 16, color, 600, "end")
            emit("</g>")
    box(607, 220, 1, end - 220, "#b7c8d3")
    text(28, 770, "Per-call latency on qualified SELECTs", 19, INK, 700)
    text(1132, 770, "Both starts per engine · nearest ranks in milliseconds", 16, MUTED, 600, "end")
    for phase, label, x, total in (("first", "First calls", 28, 40), ("warm", "Calls 3–6", 600, 160)):
        box(x, 783, 532, 94, "#edf3f8", 8)
        n = data.latency[TL, phase][0]
        text(x + 14, 807, f"{label} · {n}/{total} per engine", 16, MUTED, 700)
        for dx, heading in ((382, "p50"), (515, "p95")):
            text(x + dx, 807, heading, 15, MUTED, 700, "end")
        for i, engine in enumerate((TL, OX)):
            _, low, high = data.latency[engine, phase]
            y = 836 + i * 27
            emit(f'<g id="{phase}-{engine}">')
            text(x + 14, y, engine, 17, INK, 600)
            text(x + 382, y, ms(low), 16, INK, 600, "end")
            text(x + 515, y, ms(high), 16, INK, 600, "end")
            emit("</g>")
    text(28, 905, f"Checks by start · {rss_name} in MiB", 19, INK, 700)
    text(1132, 905, rss_result, 16, MUTED, 600, "end")
    for pair, x in ((1, 28), (2, 600)):
        box(x, 918, 532, 94, "#edf3f8", 8)
        text(x + 14, 942, f"Pair {pair} in start order", 16, MUTED, 700)
        for rx, heading in ((237, "Probes"), (324, "Matched"), (425, "RSS"), (517, "Healthy")):
            text(x + rx, 942, heading, 15, MUTED, 700, "end")
        for p, pos, engine in ROSTER:
            if p != pair:
                continue
            run = starts[pair, engine]
            y = 944 + pos * 27
            emit(f'<g id="start-{pair}-{engine}">')
            text(x + 14, y, engine, 17, INK, 600)
            rss = "—" if run.rss is None else f"{run.rss / 2**20:,.1f}"
            for rx, content in ((237, f"{run.probes}/{run.gates}"), (324, f"{run.matched}/120"),
                                (425, rss), (517, "Yes" if run.healthy else "No")):
                text(x + rx, y, content, 16, INK, 600 if rx == 425 else 400, "end")
            emit("</g>")
    text(28, 1042, coverage, 17, INK, 700)
    text(28, 1072, rule, 16)
    text(28, 1099, note, 16)
    text(28, 1126, sequence_note, 16)
    text(28, 1153, status, 16, MUTED, 600)
    emit("</g></svg>")
    return "\n".join(svg) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("HTTP", "Owned"))
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--write", action="store_true", help="write the SVG instead of checking an existing one")
    args = parser.parse_args()
    need(args.output.suffix == ".svg" and not args.output.is_symlink(), "expected a regular SVG path")
    content = draw(collect(args.source, args.mode)).encode()
    if args.write:
        args.output.write_bytes(content)
    need(content == args.output.read_bytes(), "stale figure")
    print(f"{args.mode} Explore figure verified.")


if __name__ == "__main__":
    main()
