"""Render the registered L/M contrast with its four matched reversal pairs."""

from decimal import Decimal
from xml.sax.saxutils import escape

from receipts import require
from scores import root


def draw(report):
    screens = [x for x in report.screens if x["primary"]]
    require([x["pair"] for x in screens] == ["LM"] * 4, "primary rows")
    ink = "#172b42"
    line = "#ccd8df"
    muted = "#465d72"
    teal = "#006c71"
    rust = "#ac4a16"
    grid = [Decimal(x) for x in ("0.90", "1.00", "1.05", "1.10", "1.20", "1.30")]
    left, right = Decimal("0.84"), Decimal("1.36")

    def px(x):
        require(left <= x <= right, "value outside chart")
        return 171 + Decimal(530) * (x - left) / (right - left)

    svg = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="832" height="546" viewBox="0 0 832 546" role="img" aria-labelledby="title desc">',
        '<title id="title">Sorted list time divided by lexical mask time</title>',
        '<desc id="desc">All four total ratios sit near one. The first HTTP pass has a p99 ratio of 1.112. Circles show the four observed roster pairs. Diamonds show the geometric mean across eight blocks.</desc>',
        '<rect width="832" height="546" fill="white"/>',
        '<g font-family="Arial, Helvetica, sans-serif">',
    ]

    def label(x, y, s, size=13, color=ink, align="start", bold=False):
        weight = "bold" if bold else "normal"
        svg.append(
            f'<text x="{x:.2f}" y="{y}" fill="{color}" text-anchor="{align}" font-size="{size}" font-weight="{weight}">{escape(s)}</text>'
        )

    def rule(x, y, x2, y2, color, width=1, dash=False):
        stroke = ' stroke-dasharray="4 4"' if dash else ""
        svg.append(
            f'<line x1="{x:.2f}" x2="{x2:.2f}" y1="{y}" y2="{y2}" stroke="{color}" stroke-width="{width}"{stroke}/>'
        )

    def diamond(x, y, color):
        svg.append(
            f'<path d="M{x:.2f} {y - 7}l7 7-7 7-7-7z" fill="{color}" stroke="white" stroke-width="1.4"/>'
        )

    label(22, 30, "List and mask total times differ by less than 1.6% on this panel", 21, bold=True)
    label(
        22,
        53,
        "List time divided by mask time. Below 1 favors lists. Above 1 favors masks. Orange marks misses.",
        14,
        muted,
    )
    svg.append('<circle cx="29" cy="77" r="4" fill="white" stroke="#465d72" stroke-width="1.6"/>')
    label(42, 82, "One reversal pair", 13, muted)
    diamond(196, 77, ink)
    label(210, 82, "Eight-block geometric mean", 13, muted)
    rule(436, 77, 462, 77, rust, 2, True)
    label(470, 82, "Registered threshold", 13, muted)
    for j, metric in enumerate(("total", "p99")):
        top = 118 + 208 * j
        label(22, top, ("Total request time", "Block p99")[j], 15, bold=True)
        label(808, top, "Mean", 13, muted, "end", True)
        limit = grid[0] if j == 0 else grid[2]
        for tick in grid:
            x = px(tick)
            color = rust if tick == limit else muted if tick == 1 else line
            rule(x, top + 11, x, top + 162, color, 1.5 if tick in (1, limit) else 1, tick == limit)
            label(x, top, str(tick), 12, rust if tick == limit else muted, "middle", tick == limit)
        for i, cell in enumerate(screens):
            selected = [
                r[metric]
                for r in report.blocks
                if r["pair"] == "LM" and r["phase"] == cell["phase"] and r["api"] == cell["api"]
            ]
            require(len(selected) == 8, "block count")
            xs = [px(root(selected[b] * selected[b + 1], 2)) for b in range(0, 8, 2)]
            y = top + 31 + 37 * i
            interface = "Rust IDs" if cell["api"] == "ids" else "HTTP"
            label(22, y + 4, interface + " · " + cell["phase"])
            rule(min(xs), y - 5, max(xs), y - 5, line, 2)
            for index, x in enumerate(sorted(xs)):
                svg.append(
                    f'<circle cx="{x:.2f}" cy="{y + (index % 2) * 7 - 9}" r="3.5" fill="white" stroke="{muted}" stroke-width="1.5"/>'
                )
            val = cell[metric]
            color = rust if ("p99" if j else "all") in cell["failed"].split(",") else teal
            diamond(px(val), y + 9, color)
            label(808, y + 5, f"{val:.4f}", 15, color, "end", True)
        if not j:
            rule(22, top + 183, 809, top + 183, line)
    label(
        22,
        509,
        "The mean total ratio must fall below 0.90. The mean block p99 ratio must stay at or below 1.05.",
        13,
        ink,
    )
    label(
        22,
        530,
        "Each pair reverses arm order on the same 160 requests. Points show observed variation only.",
        13,
        muted,
    )
    return ("\n".join(svg + ["</g>", "</svg>"]) + "\n").encode("utf-8")
