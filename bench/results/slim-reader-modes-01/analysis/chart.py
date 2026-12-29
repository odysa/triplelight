"""Accessible, self-contained comparison plot built with the Python standard library."""
from xml.sax.saxutils import escape


def chart(cells):
    ink = "#172845"
    gray = "#495c74"
    plum = "#80396d"
    teal = "#00635c"
    title = "Compact readers compared with stock"
    desc = ("The earlier compact reader is slower in all eight COUNT settings. "
            "Grouped checks and endpoint cuts narrow that gap. Only the COUNT reopen HTTP "
            "repeat meets the stability rule against stock. Every plotted value has a text column.")
    svg = ['<svg xmlns="http://www.w3.org/2000/svg" width="1280" height="988" '
           'viewBox="0 0 1280 988" role="img" aria-labelledby="title desc">',
           f'<title id="title">{title}</title><desc id="desc">{desc}</desc>',
           '<rect width="1280" height="988" fill="white"/>',
           '<g font-family="Arial, Helvetica, sans-serif" style="font-variant-numeric:tabular-nums">']

    def text(x, y, content, size=17, color=ink, weight=400, anchor="start"):
        svg.append(f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" '
                   f'font-weight="{weight}" text-anchor="{anchor}">{escape(content)}</text>')

    def rect(x, y, width, height, fill):
        svg.append(f'<rect x="{x}" y="{y}" width="{width}" height="{height}" fill="{fill}"/>')

    def marker(arm, x, y):
        if arm == "O":
            svg.append(f'<rect x="{x - 5.5:.2f}" y="{y - 5.5}" width="11" height="11" '
                       f'fill="white" stroke="{plum}" stroke-width="2.5"/>')
        else:
            svg.append(f'<circle cx="{x:.2f}" cy="{y}" r="5.6" fill="{teal}"/>')

    def point(percent):
        if not -4 <= percent <= 10:
            raise ValueError("axis limit")
        return 346 + 36 * percent + 144

    text(30, 45, title, 32, weight=700)
    text(30, 77, "Change in query time per cell     /     Left of zero is faster     /     Eight paired blocks", 19, gray)
    marker("O", 38, 110)
    text(58, 116, "O   Earlier compact", 18, plum, 700)
    marker("B", 307, 110)
    text(327, 116, "B   Grouped checks + cuts", 18, teal, 700)
    text(671, 116, "S   Stock", 18, gray, 700)
    text(865, 116, "D   Scalar checks in the candidate binary", 18, gray, 700)
    for x, name in ((30, "Launch"), (141, "API"), (239, "Pass")):
        text(x, 161, name, weight=700)
    for p in range(-4, 11, 2):
        text(point(p), 161, f"{p:+d}%" if p else "0%", 16, gray, 600, "middle")
    cols = (("OS", 951, plum), ("BS", 1045, teal), ("BO", 1140, ink), ("BD", 1235, ink))
    for p, x, color in cols:
        text(x, 161, "/".join(p), 18, color, 700, "end")

    for j, (suite, name) in enumerate((("counts", "COUNT   /   280 transformed requests"),
                                      ("mini", "Mini   /   36 original requests"))):
        top = 176 + j * 357
        rect(16, top, 1248, 34, "#e9eff6")
        text(30, top + 24, name, 18, ink, 700)
        first = top + 35
        for i in (1, 3, 5, 7):
            rect(16, first + i * 38, 1248, 38, "#f6f8fb")
        for p in range(-4, 11, 2):
            color = ink if p == 0 else "#687c91" if p == -2 else "#d1dae4"
            dash = ' stroke-dasharray="4 4"' if p == -2 else ""
            svg.append(f'<path d="M{point(p)} {first}v304" stroke="{color}" '
                       f'stroke-width="{1.6 if p == 0 else 1}"{dash}/>')
        rows = [(k, v) for k, v in cells.items() if k.split("/")[0] == suite]
        for i, (k, v) in enumerate(rows):
            _, launch, api, phase = k.split("/")
            y = first + i * 38 + 19
            text(30, y + 6, launch.capitalize())
            text(141, y + 6, "Rust" if api == "embedded" else "HTTP")
            text(239, y + 6, phase.capitalize())
            old, new = (point(100 * (v[p]["gm"] - 1)) for p in ("OS", "BS"))
            svg.append(f'<path d="M{old:.2f} {y}H{new:.2f}" stroke="#97aabd" stroke-width="3"/>')
            marker("O", old, y)
            marker("B", new, y)
            for p, x, color in cols:
                text(x, y + 6, f'{100 * (v[p]["gm"] - 1):+.2f}%', 17, color, 600 if p == "BS" else 400, "end")
                if p != "OS" and v[p]["stable"]:
                    text(x + 3, y + 4, "*", 19, ink, 700)

    rect(16, 900, 1248, 1, "#c5d1de")
    text(30, 933, "*   B beats the named control by more than 2% overall and remains faster in every prespecified split and pair deletion.", 17, ink, 600)
    text(30, 962, "Markers use stock as the baseline. The dashed line marks −2%. Startup is separate. See the tables for losses and sensitivity.", 17, gray)
    return "\n".join(svg + ["</g>", "</svg>", ""])
