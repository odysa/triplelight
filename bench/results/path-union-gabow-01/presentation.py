"""Deterministic chart and result tables, derived from verified public observations."""

from html import escape

from capture import require
from metrics import PANELS, PROFILES

API = {"ids": "Rust IDs", "http": "HTTP"}
TITLE = {"ordinary": "Ordinary queries", "fan": "Fan challenge"}


def losses(summary, family):
    cells = [summary[family, panel] for panel in PANELS]
    return tuple(sum(cell[field] for cell in cells) for field in ("losses", "cases", "pairs"))


def chart(summary):
    ink, mild, blue, orange = "#162d44", "#425a70", "#006d89", "#af4417"
    items = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="1080" height="632" viewBox="0 0 1080 632" '
        'role="img" aria-labelledby="title description">',
        '<title id="title">Sparse path search on two synthetic workloads</title>',
        '<desc id="description">Request duration of paged Gabow G compared with sparse lowlink K. '
        'Negative changes favor G. Each line gives one interface and pass, with slower case counts.</desc>',
        '<rect width="1080" height="632" fill="#fff"/>',
        '<g font-family="Arial, Helvetica, sans-serif" font-variant-numeric="tabular-nums">',
    ]

    def text(x, y, value, size=16, weight=400, color=ink, anchor="start"):
        items.append(f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" '
                     f'fill="{color}" text-anchor="{anchor}">{escape(value)}</text>')

    def rule(x1, y1, x2, y2, color, width=1):
        items.append(f'<path d="M{x1} {y1} L{x2} {y2}" stroke="{color}" stroke-width="{width}"/>')

    rule(36, 24, 61, 24, blue, 5)
    text(74, 29, "TRIPLELIGHT    /    POSITIVE PATH DIAGONAL", 13, 700, blue)
    text(1042, 29, "LOCAL macOS    /    EIGHT PAIRED BLOCKS", 12, 700, mild, "end")
    text(36, 68, "Sparse path search on two synthetic workloads", 30, 700)
    text(36, 98, "Change in native request time for paged Gabow (G) relative to sparse lowlink (K). "
                 "Negative values favor G.", 17, color=mild)
    text(42, 136, "Interface", 14, 700, mild)
    text(156, 136, "Pass", 14, 700, mild)
    for pct in (-90, -60, -30, 0, 10):
        text(750 + 5 * pct, 136, f"{pct:+}%" if pct else "0%", 14, 700, mild, "middle")
    text(908, 136, "Change", 14, 700, mild, "end")
    text(1040, 136, "G slower", 14, 700, mild, "end")
    for i, family in enumerate(PROFILES):
        top = 150 + 198 * i
        lost, cases, _ = losses(summary, family)
        items.append(f'<rect x="32" y="{top}" width="1016" height="31" rx="4" fill="#eaf0f5"/>')
        text(42, top + 21, TITLE[family], 16, 700)
        text(1040, top + 21, f"{lost} / {cases}", 16, 700, anchor="end")
        for pct in (-90, -60, -30, 0, 10):
            x = 750 + 5 * pct
            rule(x, top + 33, x, top + 184, "#94a4b4" if not pct else "#d9e3eb", 1.5 if not pct else 1)
        for j, panel in enumerate(PANELS):
            api, phase = panel.split("_")
            row = summary[family, panel]
            value = row["pct"]
            require(-95 <= value <= 10, "outside plot scale")
            color = blue if value < 0 else orange
            y = top + 53 + j * 37
            x = f"{750 + 5 * value:.2f}"
            text(42, y + 5, API[api], weight=700)
            text(156, y + 5, phase.capitalize(), color=mild)
            rule(x, y, 750, y, color, 8)
            items.append(f'<circle cx="{x}" cy="{y}" r="6" fill="{color}"/>')
            text(908, y + 5, f"{value:+.1f}%", 17, 700, color, "end")
            text(1040, y + 5, f"{row['losses']} / {row['cases']}", anchor="end")
    rule(36, 550, 1044, 550, "#bccbd9")
    text(36, 577, "Change uses the geometric mean of eight paired ratios of summed request times. "
                  "Slower cases use the same comparison per query.", 14, color=mild)
    text(36, 604, "First and repeat share a worker. OS caches were not flushed. Background activity "
                  "makes these timings exploratory.", 14, color=mild)
    items.extend(["</g>", "</svg>"])
    return ("\n".join(items) + "\n").encode()


def badge(row):
    return f"{row['ratio']:.3f}×"


def markdown(meta, data, summary):
    results = data["report"]["results"]
    stress = results["stress"]["diagnostic"]
    fan = results["fan"]["diagnostic"]
    ordinary = results["ordinary"]
    rows = ["# Crossover results", "",
            "All workloads are synthetic. Diagnostic calls recorded the active search and memory charges. "
            "Timed calls ran separately without tracing.", "",
            "| Profile | Triples | Snapshot bytes | Processes | Diagnostics | Timed | Correct | Memory limits |",
            "|---|---:|---:|---:|---:|---:|---:|---:|"]
    for name in ("stress", "ordinary", "fan"):
        record, r = meta["profiles"][name], results[name]
        count = r["coverage"]
        diag = len(r["diagnostic"])
        require(all(f["reason"] == "memory_limit" for f in r["failures"]), "failure class")
        rows.append(f"| {name} | {record['triples']:,} | {record['stored_bytes']:,} | {r['closed']} "
                    f"| {diag} | {count['attempted'] - diag:,} | {count['correct']:,} | {count['failed']} |")
    rows.extend(["", "Snapshot bytes sum the six file lengths reported before and after each profile. "
                 "All assigned requests were attempted. No timeouts, blocked slots or unverified answers occurred.",
                 "", "## Native clocks", "",
                 "Each K/G ratio is the geometric mean of eight paired block totals. A ratio above one "
                 "favors G. Change gives the percentage difference in G time relative to K. "
                 "The last two columns count slower G cases and slower individual requests respectively.",
                 "", "| Profile | Interface | Pass | K/G | Change | Slower cases | Slower requests |",
                 "|---|---|---|---:|---:|---:|---:|"])
    for family in PROFILES:
        for panel in PANELS:
            api, phase = panel.split("_")
            r = summary[family, panel]
            rows.append(f"| {family} | {API[api]} | {phase} | {badge(r)} | {r['pct']:+.2f}% "
                        f"| {r['losses']}/{r['cases']} | {r['pairs']}/{8*r['cases']} |")
    rows.append("")
    for family in PROFILES:
        lost, cases, pairs = losses(summary, family)
        rows.append(f"* **{TITLE[family]}** had {lost}/{cases} ({lost/cases:.1%}) slower case comparisons "
                    f"and {pairs}/{8*cases} ({pairs/(8*cases):.1%}) slower individual requests.")
    observed = ordinary["probe_deltas"]
    same = sum(x["delta"]["edge_seeks"] == 0 for x in observed)
    rows.extend(["", "### Ordinary controls", "",
                 f"Physical successor probes were unchanged in {same}/{len(observed)} directly matched "
                 "diagnostic case and interface pairs. The ordinary suite includes unsupported forms. "
                 "A missing marker gives no direct credit. See [every diagnostic decision](diagnostics.tsv).",
                 "", "U runs the K executable with the selector unset. W does the same for G. U/W "
                 "measures variation between the disabled builds. U/K and W/G compare within each build.",
                 "", "| Interface | Pass | U/W | U/K | W/G | Lowest K/G case | K/G |",
                 "|---|---|---:|---:|---:|---|---:|"])
    for panel in PANELS:
        api, phase = panel.split("_")
        r = ordinary["timing"][panel]
        controls = r["overall"]["clocks"]["native"]["ratio"]
        values = " | ".join(f"{controls[key]['gm']:.3f}×" for key in ("U_over_W", "U_over_K", "W_over_G"))
        worst = r["worst_native"]["K_over_G"]
        rows.append(f"| {API[api]} | {phase} | {values} | {worst['case']} | {worst['gm']:.3f}× |")
    rows.extend(["", "### Fan order and physical probes", "",
                 "The two interfaces agreed on each row below. Counts refer to the physical predicate "
                 "probes in the diagnostic traversal. The logical successor totals come from the model. "
                 "The generic evaluator was omitted on fan.", "",
                 "| Vertices | First predicate | K observed | G observed | K prediction error | G prediction error |",
                 "|---:|---|---:|---:|---:|---:|"])
    for label in sorted({r["case"] for r in fan}):
        seen, delta = [], []
        for arm in "KG":
            a, b = [r for r in fan if r["case"] == label and r["arm"] == arm]
            require(a["event"] == b["event"], "fan API comparison")
            seen.append(a["event"]["edge_seeks"])
            delta.append(a["interpretation"]["observed_minus_predicted"])
        first = "q" if label.endswith("_swapped") else "p"
        rows.append(f"| {a['event']['candidates']:,} | {first} | {seen[0]:,} | {seen[1]:,} "
                    f"| {delta[0]:,} | {delta[1]:,} |")
    rows.extend(["", "## One MiB pressure checks", "",
                 "Each row represents both interfaces. These are component reservation peaks in bytes, "
                 "excluding storage cursor bodies, input and unrelated query allocations. "
                 "Active counts include returned siblings. The star has only two DFS levels. A refusal has no latency ratio.",
                 "", "| Case | K active | G active | K bytes | G bytes | K outcome | G outcome |",
                 "|---|---:|---:|---:|---:|---|---|"])
    for label in ("cap65535", "cap65536", "wide64", "wide40960", "star64"):
        detail = []
        for arm in "KG":
            a, b = [r for r in stress if r["case"] == label and r["arm"] == arm]
            require(a["event"] == b["event"] and a["verdict"] == b["verdict"], "stress API comparison")
            detail.append((a["event"]["active_peak"], a["event"]["component_peak_bytes"], a["verdict"]))
        k, g = detail
        rows.append(f"| {label} | {k[0]:,} | {g[0]:,} | {k[1]:,} | {g[1]:,} | {k[2]} | {g[2]} |")
    rows.extend(["", "K filled the 65,535-slot stack on cap65536. Its ordinary fallback reached the "
                 "memory limit on both interfaces. U and W reached that same limit on all four chain cases "
                 "and matched the star on both interfaces. [All 18 failed requests](failures.tsv) are retained. "
                 "A failure contributes neither an answer nor a timing ratio.", ""])
    return "\n".join(rows).encode()
