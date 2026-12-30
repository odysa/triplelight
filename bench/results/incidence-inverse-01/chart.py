"""A deterministic, self-contained SVG over the exact integers in pages.tsv."""


def diagram(rows):
    require_order = [(4096, "weave"), (4096, "adaptive"), (16384, "weave"), (16384, "adaptive")]
    if [(d["page_B"], d["mode"]) for d in rows] != require_order:
        raise ValueError("page chart order")
    parts = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1140 600" role="img" aria-labelledby="title desc">',
        '<title id="title">The metadata cost of local inversion</title>',
        '<desc id="desc">For adaptive inversion the total upper charge is 51.3% of prefix pages at 4 KiB and 114.3% at 16 KiB. In lanes that lose on residual pages alone, the share of slots grows from 20.1% to 37.8%.</desc>',
        '<rect width="1140" height="600" fill="#ffffff"/>',
        '<g font-family="Arial, Helvetica, sans-serif" font-variant-numeric="tabular-nums">',
    ]

    def text(x, y, label, size=18, color="#152939", weight=400, anchor="start"):
        parts.append(
            f'<text x="{x:.2f}" y="{y}" font-size="{size}" font-weight="{weight}" fill="{color}" text-anchor="{anchor}">{label}</text>'
        )

    def rect(x, y, w, h, fill):
        parts.append(f'<rect x="{x:.2f}" y="{y}" width="{w:.2f}" height="{h}" fill="{fill}"/>')

    ink = "#152939"
    muted = "#485c6b"
    colors = ["#0b635b", "#86b0d8", "#f1b357"]
    text(34, 47, "The metadata cost of local inversion", 32, ink, 700)
    text(
        34,
        79,
        "One request for each of 937,257,820 I slots. The first-hit scan sets the 100% baseline at each page size.",
        19,
        muted,
    )
    for x, c, label in zip(
        [35, 310, 640],
        colors,
        ["Checked residual pages", "Complete index lane charge", "Two directory page charges"],
    ):
        rect(x, 106, 20, 17, c)
        text(x + 30, 121, label, 18)
    rect(32, 145, 1076, 1, "#ccd8df")
    x0 = 223
    unit = 4.40
    text(34, 193, "Page", 17, muted, 600)
    text(113, 193, "Method", 17, muted, 600)
    for x, label in ((925, "Total upper"), (1098, "Slots in")):
        text(x, 172, label, 17, muted, 600, "end")
        text(x, 193, "charge" if x == 925 else "losing lanes", 17, muted, 600, "end")
    for t in (0, 25, 50, 75, 100, 125):
        x = x0 + t * unit
        text(
            x, 193, str(t) + "%", 16, ink if t == 100 else muted, 700 if t == 100 else 400, "middle"
        )
        rect(x, 204, 1, 250, "#dfe6eb")
    for i, r in enumerate(rows):
        y = [217, 274, 350, 407][i]
        if i % 2 == 0:
            text(34, y + 55, f"{r['page_B'] // 1024} KiB", 18, ink, 700)
        text(113, y + 26, "Weave" if i % 2 == 0 else "Adaptive", 18, ink, 500)
        x = x0
        for j, key in enumerate(("checked_residual", "lane_charge", "directory_charge")):
            value = 100 * r[key] / r["prefix"]
            width = value * unit
            rect(x, y, width, 38, colors[j])
            if j == 0:
                text(x + width / 2, y + 26, f"{value:.1f}%", 17, "#ffffff", 700, "middle")
            x += width
        ratio = float(r["with_two_percent"])
        text(925, y + 27, f"{ratio:.1f}%", 23, "#9b4917" if ratio > 100 else "#07574f", 700, "end")
        text(1098, y + 26, f"{float(r['losing_percent']):.1f}%", 21, ink, 500, "end")
    parts.append(
        f'<path d="M{x0 + 100 * unit:.2f} 202 V457" stroke="#374c5c" stroke-width="2" stroke-dasharray="4 4"/>'
    )
    rect(32, 331, 1076, 1, "#dce5eb")
    rect(32, 473, 1076, 98, "#f2f6f8")
    text(
        48,
        502,
        "A losing lane spends more residual pages in total than its prefix scans. The last column counts its slots.",
        17,
    )
    text(
        48,
        529,
        "The total also charges all pages of the selected index lane and two directory pages per request.",
        17,
    )
    text(
        48,
        556,
        "An upper charge above 100% leaves the comparison open. These are logical page counts.",
        17,
    )
    parts.extend(["</g>", "</svg>"])
    return ("\n".join(parts) + "\n").encode("ascii")
