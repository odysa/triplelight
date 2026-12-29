"""Render tabular results and an accessible, self-contained SVG."""
from collections import Counter
from xml.sax.saxutils import escape

from checks import API, ARMS, PROBES, require

TITLES = ("S stock", "U unset", "P packed", "C compact")


def setting(q, api, sample):
    return f"{q} · {API[api]} · {sample}"


def label(c):
    return setting(c["case"], c["api"], c["sample"])


def tally(counts):
    matches = counts.get("match", 0)
    failures = counts.get("memory_limit", 0)
    return f"{matches}/{sum(counts.values())}" + (f" · {failures} M" if failures else "")


def peaks(data, api, arm, field):
    return [r[field]/2**20 for r in data["timed_process_peaks"]
            if (r["case"], r["api"], r["arm"]) == ("T", api, arm)]


def span(values):
    require(len(values) == 4, "peak coverage")
    return f"{min(values):,.2f}–{max(values):,.2f}"


def markdown(data):
    out = ["# Four WDBench path cases under a 1 GiB query budget", ""]
    grid = data["cells"]
    pairs = list(data["controls"])

    def table(headings, rows):
        out.extend(["| " + " | ".join(headings) + " |", "|---|" + "---:|"*(len(headings)-1)])
        for row in rows:
            out.append("| " + " | ".join(map(str, row)) + " |")
        out.append("")

    out += ["Each numerator counts typed matches. Every assigned request stays in its denominator.",
            "**M** denotes a query memory limit. All three audits had complete evidence. Exit 3 is",
            "the expected upstream status for a structurally complete audit with query failures.",
            "All six requested positive traces were accepted. See the [trial design](README.md).", ""]
    table(["Phase", "Expected audit exit", "Workers", "Matches / assigned", "Accepted traces"],
          ([p, z["expected_audit_exit"], z["services"], tally(z["outcomes"]),
            z["target_trace"].get("accepted", 0)] for p, z in data["phases"].items()))
    out += ["## Timed completion", "",
            "S runs stock. U runs the patched binary without a selector. P and C request packed",
            "and compact state on that same binary. Assignment totals count two APIs and two passes",
            "in four blocks. Repeats use the original worker. T is a single query, repeated 16 times",
            "per arm. A, B and D are three controls, each repeated 16 times per arm.", ""]
    table(["Timed assignments", *TITLES],
          ([title, *(tally(data["timed_assignments"][k][a]) for a in ARMS)]
           for k, title in (("target", "Target T"), ("controls", "Controls"))))
    table(["Case · API · pass", *TITLES],
          ([label(c), *(tally(Counter(c["outcomes"][a])) for a in ARMS)] for c in grid))

    def paired(z):
        return " / ".join(str(z[k]) for k in ("both", "numerator_only", "denominator_only", "neither"))

    out += ["For T each entry counts paired blocks with both correct, numerator only, denominator",
            "only and neither. A query rejection receives no time credit. The presentation keeps",
            "T completion-only, including the two successful arms. All clocks remain in the data.", ""]
    table(["T · API · pass", *pairs],
          ([label(c), *(paired(c["pairs"][p]) for p in pairs)] for c in grid if c["case"] == "T"))

    out += ["## Scratch accounting on T", "",
            "Each candidate incurs an 8-byte entry and either 28 or 20 bytes of strongly connected",
            "component (SCC) state. The subtotal includes both charges. Its fraction of 1 GiB does",
            "not measure all live allocations. The shared-endpoint oracle projects away edges to",
            "unshared leaves, so its projected domain cannot bound the executor's candidate count.", "",
            "The pilot requested compact state only. The diagnostic also ran S and U on T. Both",
            "returned memory limits on both APIs without a union event. None of the 24 diagnostic",
            "control calls emitted a union event. Trace-free timing cannot confirm activation.",
            "Seek columns give instrumented counts. They do not measure physical reads.", ""]
    table(["Trace on T", "Candidates", "SCC B", "Subtotal B", "Budget",
           "Count / fill / edge / order seeks"],
          ([f'{t["phase"]} · {API[t["api"]]} · {t["arm"]}', t["candidates"], t["scc_bytes"],
            t["subtotal_bytes"], f'{t["budget_fraction"]:.2%}', " / ".join(str(t[k]) for k in PROBES)]
           for t in data["target_traces"]))
    for api, s in data["savings"].items():
        out += [f'{API[api]} diagnostics for C used {s["bytes"]:,} fewer reserved SCC bytes than P '
                f'and recorded {s["added_edge_seeks"]:,} additional edge seeks.', ""]

    out += ["## Process peaks on T", "",
            "The ranges cover four workers per row, including failures. Each worker serves both passes",
            "and contributes one peak. RSS belongs to that process. The separate 12 GiB cgroup includes",
            "the collector and file cache. The query budget can reject a request below that limit.", ""]
    table(["Timed API · arm", "Worker RSS MiB", "Cgroup peak MiB"],
          ([API[api]+" · "+arm, span(peaks(data, api, arm, "worker_peak_bytes")),
            span(peaks(data, api, arm, "group_peak_bytes"))] for api in API for arm in ARMS))

    out += ["## Paired latency on singleton controls", "",
            "Each entry gives the geometric mean of four within-block time ratios and the number of",
            "blocks where the numerator was slower. Above one means more time. A comparison requires",
            "all four matches on both arms for that case, API and pass. Comparisons reuse clocks.",
            "The denominator is the second arm. No timeout or memory rejection receives an imputed time.",
            "", "Cold describes the page survey before opening. Readiness can warm pages before the",
            "first request. Repeat runs on the same worker. Rust IDs excludes typed export. HTTP",
            "includes a new connection and response drain. Wall time includes the helper exchange",
            "and excludes opening, grading and archival.", ""]

    def ratio(z, k):
        return f'{z[k]["geometric_ratio"]:.5f} ({z[k]["slower"]}/4)' if k in z else "—"

    for k, title in (("native_ns", "Native"), ("wall_ns", "Request wall")):
        table([title+" · case · API · pass", *pairs],
              ([label(c), *(ratio(c["pairs"][p], k) for p in pairs)]
               for c in grid if c["case"] != "T"))

    out += ["## Slower pairs", "",
            "A setting is one control, API and pass. Counts cover all eligible settings and their",
            "four paired blocks, without averaging times across settings. Worst block gives the",
            "largest individual time ratio and its one-based block number. These extrema are",
            "observations from this panel. Four blocks cannot support tail inference.", ""]
    def loss(p, k):
        r = data["controls"][p][k]
        g, *cell = r["worst_cell"]
        v, q, api, sample, block = r["worst_block"]
        return [p, f'{r["slower_cells"]}/{r["eligible"]}', f'{r["slower_blocks"]}/{4*r["eligible"]}',
                f'{g:.5f} · {setting(*cell)}', f'{v:.5f} · {setting(q, api, sample)} · {block}']
    for k, title in (("native_ns", "Native"), ("wall_ns", "Request wall")):
        table([title, "Slower settings", "Slower blocks", "Worst setting", "Worst block"],
              (loss(p, k) for p in pairs))
    return "\n".join(out)


def chart(data):
    """Per-API completion matrix and the two observed reservation components."""
    ink, muted = "#172843", "#415671"
    teal, rust, blue = "#07665d", "#943e16", "#2d527e"
    title = "One repeated endpoint under a 1 GiB query budget"
    desc = ("For query T, stock and the unset selector returned a memory limit on every call. "
            "Both explicit strategies matched on every call. The second panel separates SCC "
            "and candidate charges in diagnostic traces. Tables give exact values.")
    svg = ['<svg xmlns="http://www.w3.org/2000/svg" width="1140" height="734" '
           'viewBox="0 0 1140 734" role="img" aria-labelledby="title desc">',
           f'<title id="title">{title}</title><desc id="desc">{desc}</desc>',
           '<rect width="1140" height="734" fill="#ffffff"/>',
           '<g font-family="Arial, Helvetica, sans-serif" style="font-variant-numeric:tabular-nums">']

    def text(x, y, value, size=18, weight=400, color=ink, anchor="start"):
        svg.append(f'<text x="{x}" y="{y}" fill="{color}" font-size="{size}" text-anchor="{anchor}" '
                   f'font-weight="{weight}">{escape(str(value))}</text>')

    def rect(x, y, width, height, color):
        svg.append(f'<rect x="{x:.2f}" y="{y}" width="{width:.2f}" height="{height}" fill="{color}"/>')

    text(30, 47, title, 33, 700)
    text(30, 82, "WDBench target T   /   Typed matches out of four scheduled calls per setting", 20, 400, muted)
    for x, heading in ((30, "Reader"), (315, "Rust · first"), (505, "Rust · repeat"),
                       (695, "HTTP · first"), (885, "HTTP · repeat"), (1064, "Total")):
        text(x, 132, heading, 19, 700, ink, "start" if x == 30 else "middle")
    target = [c for c in data["cells"] if c["case"] == "T"]
    for i, arm in enumerate(ARMS):
        y = 148 + 51*i
        text(30, y+30, TITLES[i], 20, 700)
        for j, c in enumerate(target):
            n = c["outcomes"][arm].count("match")
            x = 315 + 190*j
            rect(x-91, y, 182, 46, "#e0f2ef" if n == 4 else "#fbebe2")
            text(x, y+30, f"{n} / 4", 21, 700, teal if n == 4 else rust, "middle")
        outcome = data["timed_assignments"]["target"][arm]
        text(1064, y+30, f'{outcome.get("match",0)} / {sum(outcome.values())}', 19, 700, ink, "middle")
    text(30, 382, "All missed calls hit the query memory limit. Each repeat ran on its first call’s worker.", 18, 400, muted)
    rect(30, 407, 1080, 1, "#b5c1d1")

    def diagnostic(arm):
        rows = [r for r in data["target_traces"] if r["phase"] == "diagnostic" and r["arm"] == arm]
        for k in ("candidates", "candidate_bytes", "scc_bytes", "subtotal_bytes", "edge_seeks"):
            require(rows[0][k] == rows[1][k], "diagnostic APIs differ")
        return rows[0]

    packed, compact = map(diagnostic, "PC")
    text(30, 451, f'Diagnostic reservations for {packed["candidates"]:,} candidates', 25, 700)
    text(30, 482, "The two APIs reported identical charges. These bars show only the two reserved components.", 18, 400, muted)
    scale = 610 / packed["subtotal_bytes"]
    for i, r in enumerate((packed, compact)):
        y = 508 + i*57
        text(30, y+28, TITLES[i+2], 20, 700)
        x = 205
        for key, color in (("candidate_bytes", blue), ("scc_bytes", teal)):
            width = scale * r[key]
            rect(x, y, width, 42, color)
            text(x + width/2, y+28, f'{r[key]:,}', 19, 700, "white", "middle")
            x += width
        text(x+18, y+28, f'{r["subtotal_bytes"]:,} bytes', 19, 700)
    rect(205, 633, 18, 18, blue)
    rect(425, 633, 18, 18, teal)
    text(233, 648, "Candidate entries", 17)
    text(453, 648, "Strongly connected component state", 17)
    saving = packed["subtotal_bytes"] - compact["subtotal_bytes"]
    extra = compact["edge_seeks"] - packed["edge_seeks"]
    text(30, 699, f"Compact reserved {saving:,} fewer bytes and made {extra:,} extra edge seeks in each diagnostic.", 20, 700)
    return "\n".join(svg + ["</g>", "</svg>", ""])
