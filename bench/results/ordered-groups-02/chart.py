"""Draw the paired time ratios and the descriptive controls from the same report."""

from decimal import Decimal
from html import escape

from receipts import require

NAVY = "#122a45"
GRAY = "#466074"
RULE = "#d5e0e6"
WARNING = "#a33a18"
COLORS = {"FW": "#005eb3", "MW": "#006e60"}
NAMES = {"ids": "Rust IDs", "http": "HTTP"}


def axis(value):
    if not isinstance(value, Decimal):
        value = Decimal(value.numerator) / value.denominator
    require(Decimal(".4") <= value <= Decimal("1.1"), "block ratio outside plot")
    return int((value * 600).to_integral_value()) + 20


def draw(report):
    tags = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="800" viewBox="0 0 1200 800" '
        'role="img" aria-labelledby="title desc" font-family="system-ui, Arial, sans-serif">',
        '<title id="title">Ordered projection across eight reversed-order rosters</title>',
        '<desc id="desc">Candidate over control time. Grouped packed F and lexical mask M pass all '
        "eight primary screens versus packed W. All primary screens pass each matched-roster "
        "deletion. The HTTP comparison of M to F misses the ten percent target in both passes.</desc>",
        '<rect width="1200" height="800" fill="white"/>',
    ]
    add = tags.append

    def text(x, y, msg, size=16, color=NAVY, weight=400, anchor="start"):
        add(
            f'<text x="{x}" y="{y}" fill="{color}" font-size="{size}" font-weight="{weight}" '
            f'text-anchor="{anchor}">{escape(str(msg))}</text>'
        )

    def line(x, y, x2, y2, color=RULE, stroke=1, dash="none"):
        add(
            f'<line x1="{x}" x2="{x2}" y1="{y}" y2="{y2}" stroke="{color}" '
            f'stroke-width="{stroke}" stroke-dasharray="{dash}"/>'
        )

    text(32, 45, "Ordered projection with both arm orders on each roster", 31, NAVY, 700)
    text(
        32,
        79,
        "Each dot combines one roster in both arm orders. Diamonds show overall time ratios. Lower is faster.",
        18,
        GRAY,
    )
    labels = [(32, "Interface"), (130, "Pass"), (198, "Pair")]
    for x, t in labels:
        text(x, 123, t, 15, GRAY, 600)
    for x, t in (
        (758, "Total"),
        (844, "p99"),
        (928, "RSS"),
        (1040, "Matched"),
        (1168, "Both orders"),
    ):
        text(x, 123, t, 15, GRAY, 600, "end")
    text(260, 121, "Candidate / control time", 15, GRAY, 600)
    text(560, 121, "target", 14, GRAY, 500, "middle")
    text(620, 121, "equal", 14, GRAY, 500, "middle")
    for i in range(4):
        y = 171 + i * 82
        if i % 2 == 0:
            add(f'<rect x="24" y="{y}" width="1152" height="82" fill="#f4f8fa"/>')
        line(24, y, 1176, y)
    line(24, 499, 1176, 499)
    for k in (4, 5, 6, 7, 8, 9, 10, 11):
        x = 20 + 60 * k
        line(
            x,
            166,
            x,
            499,
            GRAY if k in (9, 10) else RULE,
            1.4 if k == 10 else 1,
            "4 4" if k == 9 else "none",
        )
        text(x, 154, f"{k / 10:.1f}", 14, GRAY, 500, "middle")

    lookup = {(r["api"], r["phase"], r["pair"]): r for r in report.screens}
    order = [(api, p) for api in NAMES for p in ("first", "repeat")]
    for j, (api, phase) in enumerate(order):
        y = 212 + 82 * j
        text(32, y + 6, NAMES[api], 16, NAVY, 600)
        text(130, y + 6, phase)
        for pair, dy in (("FW", -20), ("MW", 20)):
            h = y + dy
            color = COLORS[pair]
            row = lookup[api, phase, pair]
            text(198, h + 6, "/".join(pair), 16, color, 700)
            values = [
                axis(b["paired"])
                for b in report.rosters
                if (b["api"], b["phase"], b["pair"]) == (api, phase, pair)
            ]
            require(len(values) == 8, "chart roster coverage")
            line(min(values), h, max(values), h, color, 1.3)
            for x, off in zip(values, (-12, 8, -4, 12, -8, 4, -1, 1), strict=True):
                add(f'<circle cx="{x}" cy="{h + off}" r="3.4" fill="{color}" opacity="0.60"/>')
            x = axis(row["total"])
            add(
                f'<path d="M{x} {h - 9}l9 9-9 9-9-9Z" fill="{color}" stroke="white" stroke-width="1.6"/>'
            )
            for x, k in ((758, "total"), (844, "p99"), (928, "rss")):
                ink = color if k == "total" else WARNING if row[k] > 1 else NAVY
                text(x, h + 6, f"{row[k]:.3f}", 17, ink, 700 if k == "total" else 450, "end")
            for x, k in ((1040, "paired_losses"), (1168, "both_orders")):
                text(x, h + 6, f"{row[k]} / 160", 16, NAVY, 500, "end")
    text(
        32,
        532,
        "Matched counts slower log medians across rosters. Both orders counts forms slower in both order subsets.",
        16,
        GRAY,
    )
    text(32, 580, "Descriptive comparisons", 21, NAVY, 700)
    for x, (pair, name) in zip(
        (540, 740, 940, 1140),
        (("WA", "W / A"), ("FA", "F / A"), ("MA", "M / A"), ("MF", "M / F")),
        strict=True,
    ):
        text(x, 580, name, 16, GRAY, 700, "end")
        for j, (api, phase) in enumerate(order):
            r = lookup[api, phase, pair]
            y = 615 + 32 * j
            passed = r["passed"]
            text(
                x,
                y,
                f"{r['total']:.3f}" + ("" if passed else " *"),
                17,
                NAVY if passed else WARNING,
                500 if passed else 700,
                "end",
            )
    for j, (api, phase) in enumerate(order):
        text(32, 615 + 32 * j, NAMES[api] + "  /  " + phase, 16, NAVY, 500)
    line(24, 726, 1176, 726)
    text(
        32,
        755,
        "* Both HTTP M / F totals miss the 0.90 target. These secondary comparisons do not decide the primary result.",
        16,
        WARNING,
    )
    text(
        32,
        782,
        "A ordinary sort   ·   W packed sort   ·   F grouped packed sort   ·   M lexical mask   ·   Single host, one caller, fixed panel",
        15,
        GRAY,
    )
    return ("\n".join([*tags, "</svg>"]) + "\n").encode("utf-8")
