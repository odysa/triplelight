"""Human-readable results for one paired campaign. Never pool distinct sessions."""

from capture import require
from metrics import PANELS, PROFILES, rates

API = {"ids": "Rust IDs", "http": "HTTP"}


def heatmap(candidate, summary):
    title = {"H": "Bounded prefix", "E": "Exact age"}[candidate]
    svg = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="1000" height="386" viewBox="0 0 1000 386" '
        'role="img" aria-labelledby="title desc">',
        f'<title id="title">G / {candidate} paired native time ratios</title>',
        '<desc id="desc">Time ratios for the nested and ordinary panels and three nested subsets. '
        'Blue indicates faster than G and orange indicates slower. Exact ratios follow in the tables.</desc>',
        '<rect width="1000" height="386" fill="#f8fafc" rx="12"/>',
        '<g font-family="system-ui, sans-serif" fill="#173347">',
    ]

    def label(x, y, text, size, weight=500, anchor="middle", color="#173347"):
        svg.append(f'<text x="{x}" y="{y}" text-anchor="{anchor}" font-size="{size}" '
                   f'font-weight="{weight}" fill="{color}">{text}</text>')

    label(24, 37, f"{title}   ·   G / {candidate}", 24, 720, "start")
    label(976, 36, "Paired native time    ·    eight blocks", 16, 510, "end")
    for i, panel in enumerate(PANELS):
        api, phase = panel.split("_")
        label(370 + i * 174, 79, f"{API[api]}  {phase}", 17, 610)
    rows = [("Nested · all 18", "nested"), ("k = 8, 256 children", "cut08"),
            ("k = 9, 256 children", "cut09"), ("Reversed vertex ranks", "permutation"),
            ("Ordinary · all 11", "ordinary")]
    for j, (caption, group) in enumerate(rows):
        y = 90 + 49 * j + (8 if j == 4 else 0)
        label(24 if j in (0, 4) else 48, y + 28, caption, 18, 660 if j in (0, 4) else 460, "start")
        for i, panel in enumerate(PANELS):
            x = 370 + i * 174
            ratio = summary[group, panel]["ratio"]
            if ratio >= 2:
                fill, ink = "#15587d", "#ffffff"
            elif ratio > 1:
                fill, ink = "#d7ecf7", "#104363"
            elif ratio < 1:
                fill, ink = "#fbe0c9", "#893700"
            else:
                fill, ink = "#e2e8f0", "#173347"
            svg.append(f'<rect x="{x - 84}" y="{y}" width="168" height="43" rx="5" fill="{fill}"/>')
            label(x, y + 29, f"{ratio:.3f}×", 20, 630, color=ink)
    label(24, 368, f"Above 1× favors {candidate}. Dark blue marks ≥2×. Orange favors G.", 16, 490, "start")
    svg.extend(["</g>", "</svg>"])
    return ("\n".join(svg) + "\n").encode()


def edge_table(candidate, results):
    probes = results["nested"]["diagnostic"]
    rows = {(r["api"], r["arm"], r["case"]): r["event"]["edge_seeks"] for r in probes}

    def value(name, arm):
        a, b = (rows[api, arm, name] for api in API)
        require(a == b, "interface probe disagreement")
        return f"{a:,}"

    lines = [
        "## Physical successor seeks",
        "",
        "Both interfaces gave these counts. The first two columns of counts use p first. "
        "The last two swap p and q. Only the k = 8 and k = 9 rows below were timed.",
        "",
        f"| Ancestors k | Children | G · p | {candidate} · p | G · q | {candidate} · q |",
        "|---:|---:|---:|---:|---:|---:|",
    ]
    for k, n in ((7, 64), (8, 256), (9, 256), (10, 64), (33, 64)):
        cells = [value(f"cut{k:02}" + suffix, arm)
                 for suffix in ("", "_swapped") for arm in ("G", candidate)]
        lines.append(f"| {k} | {n} | " + " | ".join(cells) + " |")
    lines.extend([
        "",
        "Each [paired diagnostic](probes.tsv) below required two accepted searches and matching answers. "
        "A rise in peak bucket probes describes one internal cost. It does not measure total CPU work.",
        "",
        "| Profile | Case/API pairs | Fewer seeks | Same | More | Higher bucket peak | Changed peak charge |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ])
    for family in ("nested", "ordinary", "stress"):
        cells = results[family]["probe_deltas"]
        require(all(r["both_match"] for r in cells), "invalid probe pair")
        differences = [row["delta"] for row in cells]
        seeks = [d["edge_seeks"] for d in differences]
        fewer, same, more = sum(x < 0 for x in seeks), seeks.count(0), sum(x > 0 for x in seeks)
        peak = sum(d["bucket_peak"] > 0 for d in differences)
        changed = sum(d["component_peak_bytes"] != 0 for d in differences)
        lines.append(f"| {family} | {len(cells)} | {fewer} | {same} | {more} | {peak} | {changed} |")
    return lines


def report(candidate, meta, data, summary):
    results = data["report"]["results"]
    lines = [
        f"# G / {candidate} paired session",
        "",
        "**Native time ratio** is G time divided by candidate time. Above 1× favors the candidate. "
        "Each value is a geometric mean of eight paired block ratios. Each nested subset includes both predicate orders. "
        "See the [study design](../README.md) for clocks and controls.",
        "",
        "![Paired time ratios](overview.svg)",
        "",
        "| Profile | Interface | Pass | Ratio | Time change | Slower blocks | Slower cases | Slower requests |",
        "|---|---|---|---:|---:|---:|---:|---:|",
    ]
    for family in PROFILES:
        for panel in PANELS:
            api, phase = panel.split("_")
            r = summary[family, panel]
            lines.append(f"| {family} | {API[api]} | {phase} | {r['ratio']:.3f}× | {r['pct']:+.2f}% "
                         f"| {r['blocks']}/8 | {r['losses']}/{r['cases']} | {r['pairs']}/{8 * r['cases']} |")
    lines.extend([
        "",
        "A slower case has a ratio below one across the eight blocks. A slower request loses its individual "
        "block comparison. The [full case table](cases.tsv) keeps both counts. The [strata](strata.tsv) "
        "also show the other nested subsets and ordinary arities.",
        "",
        "## Ordinary controls",
        "",
        f"U/G and W/{candidate} compare disabled and enabled execution in the same binary. "
        "U/W compares the two disabled builds. Each ratio divides the left time by the right time.",
        "",
        f"| Interface | Pass | U/G | W/{candidate} | U/W |",
        "|---|---|---:|---:|---:|",
    ])
    for panel in PANELS:
        api, phase = panel.split("_")
        blocks = results["ordinary"]["timing"][panel]["overall"]["clocks"]["native"]["block_totals_ns"]
        values = [rates(blocks[x], blocks[y])[0] for x, y in ("UG", "W" + candidate, "UW")]
        lines.append(f"| {API[api]} | {phase} | " + " | ".join(f"{v:.3f}×" for v in values) + " |")
    lines.extend(["", *edge_table(candidate, results)])
    lines.extend([
        "",
        "## Attempt accounting",
        "",
        "| Profile | Triples | Snapshot bytes | Workers | Diagnostic | Timed | Matched | Memory limits |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ])
    for name in ("stress", "nested", "ordinary"):
        spec, section = meta["profiles"][name], results[name]
        diag = len(section["diagnostic"])
        coverage = section["coverage"]
        require(coverage["attempted"] == coverage["assigned"] and not coverage["unverified"],
                "incomplete coverage")
        lines.append(f"| {name} | {spec['triples']:,} | {spec['stored_bytes']:,} | {section['closed']} "
                     f"| {diag} | {coverage['attempted'] - diag:,} | {coverage['correct']:,} "
                     f"| {coverage['failed']} |")
    lines.extend([
        "",
        "All 16 [memory refusals](failures.tsv) came from disabled controls on four chains at 1 MiB. "
        "Each enabled arm matched all ten pressure answers. None of the pressure calls entered timing.",
        "",
        "The [forecast ledger](forecasts.tsv) preserves all eight original fill errors among 168 nested "
        "diagnostics. The post hoc endpoint column is separate from the original model verdict.",
        "",
        "Other tables cover [every diagnostic](diagnostics.tsv), [block totals](blocks.tsv), "
        "[all contrasts and losses](contrasts.tsv), [latencies and rates](clocks.tsv) "
        "and [worker lifetimes and RSS](workers.tsv).",
        "",
        "Background CPU samples include all 27 busiest processes in the total. One full core is 100%.",
        "",
        "| Sample | fseventsd | WindowServer | Top 27 total |",
        "|---|---:|---:|---:|",
    ])
    for key in ("before", "after"):
        ctx = meta["context"][key]
        lines.append(f"| {key} | {ctx['fseventsd']}% | {ctx['WindowServer']}% | {ctx['top27']}% |")
    return ("\n".join(lines) + "\n").encode()
