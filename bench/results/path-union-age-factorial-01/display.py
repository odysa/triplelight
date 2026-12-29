"""Build the interaction chart and loss tables directly from paired native observations."""


from findings import MEASURES, PASSES, PROFILES

WINDOWS = ("01", "02", "03")
API = {"ids": "Rust IDs", "http": "HTTP"}


def chart(values):
    svg = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="1320" height="608" viewBox="0 0 1320 608" '
        'role="img" aria-labelledby="title desc">',
        '<title id="title">Two sparse path optimizations in three measurement windows</title>',
        '<desc id="desc">Each cell shows the signed percentage difference in paired native time. '
        'N combines both techniques. The last group compares N against a multiplicative prediction. '
        'A lower number means a shorter measured time.</desc>',
        '<rect width="1320" height="608" rx="12" fill="#f5f8fb"/>',
        '<g font-family="system-ui, sans-serif">',
    ]

    def text(x, y, label, size=16, weight=500, anchor="middle", ink="#122f46"):
        svg.append(f'<text x="{x}" y="{y}" text-anchor="{anchor}" font-size="{size}" '
                   f'font-weight="{weight}" fill="{ink}">{label}</text>')

    def rect(x, y, w, h, fill):
        svg.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="4" fill="{fill}"/>')

    text(26, 38, "Two ways to skip work in a path search", 25, 700, "start")
    text(1290, 38, "Paired native time change   /   percent", 17, 570, "end")
    text(26, 78, "N combines prefix lookup (J) with exhaustion tracking (M). E uses neither.",
         17, 470, "start")
    text(26, 149, "Panel", 15, 660, "start")
    text(126, 149, "Interface", 15, 660, "start")
    blocks = [("N/E", "N / E"), ("N/J", "N / J"), ("N/M", "N / M"),
              ("interaction", "Interaction   ·   NE / JM")]
    for col, (_, title) in enumerate(blocks):
        center = 390 + 258 * col
        text(center, 118, title, 18, 700)
        for j in range(3):
            text(center + 81 * (j - 1), 149, f"W{j + 1}", 15, 630)

    def colors(d):
        if abs(d) <= 2:
            return "#e4ebf1", "#263e50"
        if d < -8:
            return "#096889", "white"
        if d > 8:
            return "#af4016", "white"
        return ("#b3deec", "#074a69") if d < 0 else ("#f8cfb3", "#782906")

    for i, panel in enumerate(PROFILES):
        top = 164 + 186 * i
        rect(12, top - 3, 1278, 175, "#ffffff")
        text(26, top + 80, panel.title(), 16, 660, "start")
        text(26, top + 104, "18 cases" if i == 0 else "11 cases", 14, 470, "start")
        for j, key in enumerate(PASSES):
            api, phase = key.split("_")
            y = top + 43 * j
            text(126, y + 25, f"{API[api]}  {phase}", 15, 500, "start")
            for col, (comp, _) in enumerate(blocks):
                for off, win in enumerate(WINDOWS):
                    x = 390 + col * 258 + (off - 1) * 81
                    d = values[win, panel, key, "all", comp]["delta"]
                    bg, fg = colors(d)
                    rect(x - 38, y + 1, 77, 38, bg)
                    text(x, y + 25, f"{d:+.2f}", 16, 620, "middle", fg)
    text(26, 555, "Blue   below −2%      /      Gray   within ±2%      /      Orange   above +2%      ·      "
         "Darker cells exceed 8% in magnitude.", 16, 590, "start")
    text(26, 584, "Negative interaction means N took less time than the product of the separate effects "
         "predicts. W2 and W3 were planned after W1.", 16, 460, "start")
    return ("\n".join(svg + ["</g>", "</svg>"]) + "\n").encode()


def signed(value):
    return f"{value:+.2f}%"


def results(table):
    rows = table.summary
    parts = [
        "# Measured time changes by window",
        "",
        "![Time and interaction by panel and window](interaction.svg)",
        "",
        "## Repeated comparisons",
        "",
        "The three values in each cell are W1, W2 and W3. Negative means less native time. "
        "Bold requires a change strictly beyond 2% with the same sign in all three windows. "
        "Classification uses exact integer products before rounding.",
        "",
        "| Panel | Interface | Pass | N/E | N/J | N/M | J/E | M/E |",
        "|---|---|---|---:|---:|---:|---:|---:|",
    ]

    def changes(panel, key, comp):
        data = [rows[w, panel, key, "all", comp] for w in WINDOWS]
        body = " / ".join(f"{v['delta']:+.2f}" for v in data)
        marks = {v["band"] for v in data}
        return f"**{body}**" if marks in ({1}, {-1}) else body

    for panel in PROFILES:
        for key in PASSES:
            api, phase = key.split("_")
            entries = " | ".join(changes(panel, key, k) for k in MEASURES[:5])
            parts.append(f"| {panel} | {API[api]} | {phase} | {entries} |")
    parts.extend([
        "",
        "## Both main effects and the interaction",
        "",
        "The prefix column combines J/E with N/M. Exhaustion combines M/E with N/J. "
        "Each uses a geometric mean. Interaction is NE/(JM), expressed as percent change from "
        "one. The same descriptive threshold applies.",
        "",
        "| Panel | Interface | Pass | Prefix | Exhaustion | Interaction |",
        "|---|---|---|---:|---:|---:|",
    ])
    for panel in PROFILES:
        for key in PASSES:
            api, phase = key.split("_")
            cells = " | ".join(changes(panel, key, k) for k in MEASURES[5:])
            parts.append(f"| {panel} | {API[api]} | {phase} | {cells} |")
    parts.extend([
        "",
        "## N/E sensitivity and losses",
        "",
        "Each omission drops both blocks of one mirror pair. The range shows the minimum and "
        "maximum time change among those omissions. The worst case is the largest candidate-time "
        "ratio, which can be below one when every case is faster.",
        "",
        "| Window | Panel | Interface | Pass | Change | Omit one pair | Slower blocks | Slower cases | Worst | Change |",
        "|---|---|---|---|---:|---:|---:|---:|---|---:|",
    ])
    for win in WINDOWS:
        for panel in PROFILES:
            for key in PASSES:
                api, phase = key.split("_")
                r = rows[win, panel, key, "all", "N/E"]
                lo, hi = (signed(100 * (r[k] - 1)) for k in ("lo", "hi"))
                parts.append(f"| W{win[1]} | {panel} | {API[api]} | {phase} | {signed(r['delta'])} "
                             f"| {lo} to {hi} | {r['slower']}/{r['blocks']} | {r['lost']}/{r['size']} "
                             f"| `{r['worst']}` | {signed(r['largest'])} |")
    parts.extend([
        "",
        "## Background activity",
        "",
        "These are CPU percentages immediately before and after each session. "
        "100% represents one core. The snapshots do not measure contention within each block.",
        "",
        "| Window | fseventsd | WindowServer | 27 busiest processes |",
        "|---|---:|---:|---:|",
    ])
    for win in WINDOWS:
        ctx, _, _ = table.context[win]
        entries = " | ".join(f"{ctx['before'][k]} → {ctx['after'][k]}" for k in
                             ("fseventsd", "WindowServer", "top27"))
        parts.append(f"| W{win[1]} | {entries} |")
    return ("\n".join(parts) + "\n").encode()


def artifacts(table):
    return {"RESULTS.md": results(table), "interaction.svg": chart(table.summary)}
