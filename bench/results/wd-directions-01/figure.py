"""Vector plot of two disjoint contributions to paired latency differences."""
from html import escape


def draw(result, modes, arms):
    ink, muted, green, rust = "#142c3d", "#456275", "#007265", "#a43a12"
    figure = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="1216" height="927" viewBox="0 0 1216 927" '
        'role="img" aria-labelledby="title desc">',
        '<title id="title">Where the time changed on WDBench</title>',
        '<desc id="desc">Compared with each baseline, the same four queries save at least 35 seconds '
        'on all six alternatives. For the remaining 1,232 verified queries, all six save time in '
        'embedded Rust and take longer over HTTP. The cohorts come from earlier analysis. '
        'Only one pass per policy and interface was measured.</desc>',
        '<rect width="1216" height="927" fill="white"/>',
        '<g font-family="Arial, Helvetica, sans-serif">',
    ]

    def text(x, y, label, size=17, fill=ink, weight=400, align="start"):
        figure.append(f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" '
                      f'text-anchor="{align}" fill="{fill}">{escape(label)}</text>')

    def rect(x, y, w, h, color):
        figure.append(f'<rect x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" fill="{color}"/>')

    def diff(z):
        return f"{z:+.1f}".replace("-", "−")

    text(36, 39, "WDBENCH     /     1.254 BILLION TRIPLES", 15, green, 700)
    text(36, 81, "Four path queries account for most of the time saved", 33, ink, 700)
    text(36, 114, "Change in total seconds against each baseline on the same 1,236 verified queries.", 19)
    text(922, 113, "−  Faster", 17, green, 700)
    text(1054, 113, "+  Slower", 17, rust, 700)

    for panel, (mode, label) in enumerate(modes):
        top = 164 + panel * 332
        baseline = result[f"baseline-{mode}"]["native_ns"]["total"] / 1e9
        text(36, top, label, 23, ink, 700)
        text(1180, top, f"Baseline total   {baseline:.2f} s", 18, muted, 400, "end")
        for x, title, align in (
            (36, "Policy", "start"), (348, "Four queries", "middle"),
            (748, "Remaining 1,232", "middle"), (1027, "Net change", "end"),
            (1180, "Over 1.5×", "end"),
        ):
            text(x, top + 38, title, 16, muted, 700, align)
        rect(36, top + 51, 1144, 1, "#bacad3")
        for j, arm in enumerate(arms[1:]):
            y = top + 73 + j * 39
            if j % 2 == 0:
                rect(28, y - 18, 1160, 37, "#f1f6f8")
            data = result[f"{arm}-{mode}"]["contrast"]
            text(36, y + 6, arm.title(), 18, ink, 600)
            for origin, key in ((514, "four_ns"), (748, "rest_ns")):
                z = data[key] / 1e9
                if abs(z) > (40 if key == "four_ns" else 12):
                    raise ValueError("update chart range")
                span = round(abs(z) * 6.7, 2)
                color = green if z < 0 else rust
                rect(origin - span if z < 0 else origin, y - 6, span, 13, color)
                end = origin + (span + 9) * (-1 if z < 0 else 1)
                text(round(end, 2), y + 6, diff(z), 17, color, 600, "end" if z < 0 else "start")
            text(1027, y + 6, diff(data["total_ns"] / 1e9), 18, ink, 700, "end")
            text(1180, y + 6, str(len(data["regressions"])), 18, ink, 400, "end")
        for zero in (514, 748):
            rect(zero, top + 51, 1, 236, "#8095a1")
    rect(36, 816, 1144, 1, "#bacad3")
    text(36, 847, "The four queries are c2rpqs/125, /129, /132 and /133, selected after the earlier W1 run.", 17)
    text(36, 874, "Over 1.5× counts individual regressions across all 1,236 matches. Each pass attempted all 2,658 queries.", 17)
    text(36, 901, "One pass per policy and interface. Order, worker restarts and cache state can affect the results.", 17, muted)
    return "\n".join(figure + ["</g>", "</svg>", ""])
