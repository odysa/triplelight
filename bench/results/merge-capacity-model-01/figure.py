"""Tabulate all PSO miss comparisons and draw the two targets at their original scale."""

from html import escape

CAPS = ("162", "163", "164")
PANELS = ("active", "bypass", "heldout")
ROLES = ("prior", "target", "repeat", "prior_target", "all")
SERIES = ("forecast", "before", "after")


def comparison(predicted, observed):
    columns = (
        "cache_mb",
        "panel",
        "role",
        *(s + "_" + arm for s in SERIES for arm in ("OO", "FO", "FO_minus_OO")),
    )
    text = ["\t".join(columns)]
    contrasts = {}
    for panel in PANELS:
        for role in ROLES:
            for mib in CAPS:
                key = (mib, panel, role)
                fields = []
                for source, phase in ((predicted, "before"), (observed, "before"), (observed, "after")):
                    oo, fo, _ = source[phase, mib, panel, role, "pso_misses"]
                    fields.extend((oo, fo, fo - oo))
                contrasts[key] = fields[2::3]
                text.append("\t".join(map(str, (*key, *fields))))
    return ("\n".join(text) + "\n").encode("ascii"), diagram(contrasts)


def signed(n):
    return (f"{n:+,}" if n else "0").replace("-", "−")


def position(n):
    if abs(n) > 2250:
        raise ValueError("miss difference outside plot limits")
    return round(478 + 0.118 * n, 2)


def diagram(rows):
    ink, muted = "#132e43", "#425768"
    navy, copper, purple = "#23668a", "#a34008", "#593891"
    names = (("active", "Active", "Feature7"), ("heldout", "Held out", "Feature3"))
    labels = (("target", "First target"), ("repeat", "Repeat"))
    description = ["Changes in shared PSO misses at 162, 163 and 164 MiB, in that order."]
    for panel, _, name in names:
        for role, label in labels:
            for i, series in enumerate(("forecast", "before timing", "after timing")):
                values = ", ".join(signed(rows[cap, panel, role][i]) for cap in CAPS)
                description.append(f"{name} {label.lower()}, {series}, {values}.")
    out = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="860" '
        'viewBox="0 0 1200 860" role="img" aria-labelledby="title desc">',
        '<title id="title">How a fence on the preceding query changes PSO cache misses</title>',
        '<desc id="desc">' + escape(" ".join(description)) + "</desc>",
        '<rect width="1200" height="860" fill="white"/>',
        '<g font-family="Arial, DejaVu Sans, sans-serif">',
    ]

    def label(x, y, text, size=18, color=ink, anchor="start", weight=400):
        out.append(
            f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" '
            f'fill="{color}" text-anchor="{anchor}">{escape(text)}</text>'
        )

    def line(x1, y1, x2, y2, color, width=1):
        out.append(
            f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{color}" stroke-width="{width}"/>'
        )

    def band(y, color):
        out.append(f'<rect x="20" y="{y}" width="1160" height="38" fill="{color}"/>')

    def before(x, y):
        out.append(
            f'<circle cx="{x}" cy="{y}" r="6.5" fill="{copper}" stroke="white" stroke-width="1.5"/>'
        )

    def after(x, y):
        out.append(
            f'<path d="M{x} {y - 8}l8 8 -8 8 -8 -8z" fill="{purple}" stroke="white" stroke-width="1.5"/>'
        )

    label(32, 43, "How a fence on the preceding query changes PSO cache misses", 30, weight=700)
    label(
        33,
        76,
        "Shared misses after types4 with its fence enabled minus disabled (FO − OO). "
        "The next two requests keep it off.",
        18,
        muted,
    )
    line(34, 109, 72, 109, navy, 11)
    label(84, 115, "Forecast", 17, navy, weight=700)
    before(224, 109)
    label(240, 115, "Before timing", 17, copper, weight=700)
    after(421, 109)
    label(438, 115, "After timing", 17, purple, weight=700)
    label(1166, 115, "Negative values mean fewer misses", 17, muted, "end")

    ticks = (-2000, -1000, 0, 1000, 2000)
    columns = ((898, "Forecast", navy), (1030, "Before", copper), (1164, "After", purple))
    band(135, "#ebf0f4")
    label(34, 160, "Call", 16, muted, weight=700)
    label(172, 160, "MiB", 16, muted, "end", 700)
    for tick in ticks:
        label(position(tick), 160, signed(tick), 16, muted, "middle")
    for x, name, color in columns:
        label(x, 160, name, 16, color, "end", 700)

    for j, (panel, title, query) in enumerate(names):
        top = 179 + j * 302
        band(top, "#f5f7f9")
        label(33, top + 26, title + "  ·  " + query, 19, weight=700)
        for tick in ticks:
            x = position(tick)
            line(x, top + 38, x, top + 294, "#899ca9" if tick == 0 else "#dbe3ea", 2 if tick == 0 else 1)
        line(29, top + 166, 1171, top + 166, "#c7d3dd")
        for r, (role, name) in enumerate(labels):
            start = top + 60 + r * 130
            label(33, start + 6, name, 17, weight=700)
            for i, cap in enumerate(CAPS):
                y = start + 42 * i
                values = rows[cap, panel, role]
                forecast, first, last = values
                label(172, y + 6, cap, 18, ink, "end")
                if forecast:
                    line(position(0), y, position(forecast), y, navy, 10)
                else:
                    line(position(0), y - 5, position(0), y + 5, navy, 3)
                before(position(first), y - 8)
                after(position(last), y + 8)
                for (x, _, color), n in zip(columns, values, strict=True):
                    label(x, y + 6, signed(n), 19, color, "end", 700)

    line(21, 781, 1179, 781, "#c7d3dd")
    label(
        33,
        809,
        "MiB is the total snapshot cache budget. The markers are offset vertically to show both sweeps.",
        17,
        muted,
    )
    label(
        33,
        836,
        "The text columns give the exact differences. The bypass control had zero difference at each budget.",
        17,
        muted,
    )
    out.append("</g></svg>")
    return ("\n".join(out) + "\n").encode()
