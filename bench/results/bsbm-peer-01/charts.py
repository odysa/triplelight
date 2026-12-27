"""Generate standalone SVG from verified numerical tables. No external fonts or scripts."""
from html import escape
import math
import design as d

INK = "#142e45"
MUTED = "#435d70"
PALE = "#f1f6fa"
DIM = "#c6d4e1"
BLUE = "#155aa6"
AMBER = "#a54900"
MINT = "#006e68"
PLUM = "#794176"


class Sheet:
    def __init__(self, width, height, heading, detail):
        self.elements = [
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
            f'viewBox="0 0 {width} {height}" role="img" aria-labelledby="title desc">',
            f'<title id="title">{escape(heading)}</title><desc id="desc">{escape(detail)}</desc>',
            '<g font-family="DejaVu Sans, Arial, sans-serif" style="font-variant-numeric:tabular-nums">',
        ]
        self.box(0, 0, width, height, "#ffffff")
        self.text(32, 40, heading, 24, INK, bold=True)
        self.text(33, 68, detail, 15, MUTED)

    def text(self, x, y, value, size=14, fill=INK, anchor="start", bold=False):
        style = ' font-weight="bold"' if bold else ""
        self.elements.append(f'<text x="{x:.2f}" y="{y:.2f}" text-anchor="{anchor}" fill="{fill}" '
                             f'font-size="{size}"{style}>{escape(str(value))}</text>')

    def box(self, x, y, width, height, fill):
        self.elements.append(f'<rect x="{x:.2f}" y="{y:.2f}" width="{width:.2f}" height="{height:.2f}" fill="{fill}"/>')

    def line(self, x, y, x2, y2, fill=DIM, width=1):
        self.elements.append(f'<line x1="{x:.2f}" y1="{y:.2f}" x2="{x2:.2f}" y2="{y2:.2f}" '
                             f'stroke="{fill}" stroke-width="{width}"/>')

    def point(self, x, y, pair):
        if pair == 1:
            self.elements.append(f'<circle cx="{x:.2f}" cy="{y:.2f}" r="4.4" fill="{BLUE}"/>')
        else:
            self.elements.append(f'<path d="M{x:.2f} {y-5:.2f}l5 5 -5 5 -5 -5Z" fill="{AMBER}"/>')

    def finish(self):
        return ("\n".join(self.elements + ["</g>", "</svg>", ""])).encode("utf-8")


def axis(values):
    positive = [x for x in values if x and x > 0]
    lower = min([-1, *[math.floor(math.log2(x)) for x in positive]])
    upper = max([1, *[math.ceil(math.log2(x)) for x in positive]])
    step = max(1, (upper - lower + 8) // 9)
    lo, hi = lower // step * step, -(-upper // step) * step
    return lo, hi, step


def display_ms(value):
    if value is None:
        return "—"
    return f"{value/1e6:.3f}" if value < 10**11 else f"{value/1e6:.1f}"


def timing(mode, pairs):
    line_height = 33
    sections = d.suite_order(mode)
    height = 170 + sum(108 + line_height * len(d.ROWS[s]) for s in sections)
    title = ("Loopback HTTP" if mode == "HTTP" else "Embedded Rust") + " · paired warm medians"
    page = Sheet(1160, height, title,
                 "Each point uses four repeated calls per engine in the same pair. Ratios above 1 indicate lower TripleLight latency.")
    for i, (x, text) in enumerate(((40, "Pair 1, TripleLight starts first"), (344, "Pair 2, Oxigraph starts first")), 1):
        page.point(x, 95, i)
        page.text(x + 14, 100, text)
    page.text(1123, 100, "Oxigraph ÷ TripleLight   ·   logarithmic scale", anchor="end")
    y = 121
    for suite in sections:
        rows = [p for p in pairs if p["suite"] == suite]
        keys = list(d.ROWS[suite])
        accepted = sum(p["strict_label"] for p in rows) // 2
        title = f"{suite}    ·    {accepted} of {len(keys)} labels paired    ·    {24 * len(keys)} calls"
        page.box(26, y, 1108, 33, INK)
        page.text(37, y + 22, title, 15, "#ffffff", bold=True)
        header = y + 55
        page.text(38, header + 10, "Label", 14, MUTED, bold=True)
        for left, name in ((123, "TripleLight · ms"), (339, "Oxigraph · ms"), (555, "Ratio")):
            page.text(left + 74, header, name, 14, INK, "middle", True)
            page.text(left + 21, header + 23, "Pair 1", 13, BLUE, "middle")
            page.text(left + 127, header + 23, "Pair 2", 13, AMBER, "middle")
        y0 = y + 90
        lo, hi, step = axis([r["ox_over_tl"] for r in rows])

        def xpos(power):
            return 757 + (power - lo) * 354 / (hi - lo)

        for n in range(len(keys)):
            if not n % 2:
                page.box(26, y0 + n * line_height, 1108, line_height, PALE)
        for k in range(lo, hi + 1, step):
            x = xpos(k)
            page.text(x, header + 22, f"{2**k:g}", 12, INK if k == 0 else MUTED, "middle")
            page.line(x, y0, x, y0 + line_height * len(keys), MUTED if k == 0 else DIM, 1.5 if k == 0 else 1)
        for n, label in enumerate(keys):
            row_y = y0 + line_height * n
            base = row_y + 21
            pair_rows = [item for item in rows if item["label"] == label]
            if not pair_rows[0]["strict_label"]:
                page.box(26, row_y, 1108, line_height, "#fff1df")
                reason = ("12 calls fail lexical equality. No paired ratio."
                          if mode == "HTTP" else "Unqualified assignment. No paired ratio.")
                page.text(123, base, reason, 14, AMBER)
            page.text(39, base, label + (" *" if label in d.ORDERED[suite] else ""), bold=True)
            if pair_rows[0]["strict_label"]:
                for i, row in enumerate(pair_rows):
                    ratio = row["ox_over_tl"]
                    color = AMBER if i else BLUE
                    for x, key in ((179, "tl_warm_ns"), (395, "ox_warm_ns")):
                        page.text(x + 106 * i, base, display_ms(row[key]), 14, color, "end")
                    page.text(609 + 106*i, base, f"{ratio:.2f}" if ratio else "—", 14, color, "end", True)
                    if ratio:
                        page.point(xpos(math.log2(ratio)), base - 10 + 11*i, i + 1)
        y = y0 + line_height * len(keys) + 18
    page.text(35, y + 13, "* Ordered result. Each label needs 24 exact checks. Each panel uses its own horizontal scale.", 14, MUTED)
    return page.finish()


def lifecycle(mode, rows):
    cohorts = d.suite_order(mode)
    endpoint = mode == "HTTP"
    canvas = Sheet(1160, 202 + 207*len(cohorts),
                   ("Loopback HTTP" if endpoint else "Embedded Rust") + " · storage and memory by start",
                   "Bars start at zero. Each metric uses the same scale across panels. Oxigraph build RSS is the higher stage peak.")
    columns = (
        ("Store", "bytes / triple", "bytes_per_triple", 1),
        ("Preparation", "M triples / s", "prep_triples_per_s", 1e6),
        ("Build peak RSS", "MiB", "prep_rss_bytes", 1 << 20),
        ("Sampled server RSS" if endpoint else "Owner peak RSS", "MiB",
         "http_sampled_max_rss_bytes" if endpoint else "owner_peak_rss_bytes", 1 << 20),
    )
    start_x = (230, 458, 686, 914)
    maxima = {key: max((row[key] or 0 for row in rows), default=0) or 1 for _, _, key, _ in columns}
    canvas.text(37, 115, "Start order", 14, MUTED, bold=True)
    for x, (heading, unit, _, _) in zip(start_x, columns):
        canvas.text(x, 101, heading, 14, INK, bold=True)
        canvas.text(x, 121, unit, 13, MUTED)
    y = 138
    for suite in cohorts:
        canvas.box(26, y, 1108, 32, INK)
        canvas.text(37, y + 22, f"{suite}    ·    {d.DATASETS[suite][0]:,} triples", 15, "#ffffff", bold=True)
        for i, row in enumerate(r for r in rows if r["suite"] == suite):
            base = y + 55 + 38*i
            if i % 2:
                canvas.box(26, base-23, 1108, 38, PALE)
            color = MINT if row["engine"] == d.TL else PLUM
            canvas.text(38, base, "Pair " + str(row["pair"]), 13, MUTED)
            canvas.text(99, base, row["engine"], 15, color, bold=True)
            for x, (_, _, key, divisor) in zip(start_x, columns):
                val = row[key]
                canvas.box(x, base-12, 126, 12, "#e1e9ef")
                if val is not None:
                    canvas.box(x, base-12, val / maxima[key] * 126, 12, color)
                places = 3 if divisor == 1e6 else 2 if divisor == 1 else 1
                caption = f"{val/divisor:.{places}f}" if val is not None else "—"
                canvas.text(x + 198, base, caption, 14, INK, "end")
        y += 207
    canvas.text(35, y + 7, "Preparation includes Oxigraph optimize. TripleLight verification is separate. Store size sums regular-file lengths.", 14, MUTED)
    qualifier = ("Server RSS is the largest observation after a three-call group. A higher instantaneous peak may have occurred."
                 if endpoint else "Owner RSS is the maximum resident set for the embedded process, including open, all exports and teardown.")
    canvas.text(35, y + 33, qualifier, 14, MUTED)
    return canvas.finish()



def transitions(mode, pairs):
    """Expose losses on first calls despite warm improvements. Use identical bands in each panel."""
    title = ("Loopback HTTP" if mode == "HTTP" else "Embedded Rust") + " · first and repeated calls"
    sections = d.suite_order(mode)
    height = 158 + sum(122 + 31 * len(d.ROWS[suite]) for suite in sections)
    page = Sheet(1160, height, title,
                 "Oxigraph time ÷ TripleLight time. Warm uses the last four calls per label. Total includes all six calls in the start.")
    for x, fill, ink, label in ((33, "#fbe6cc", AMBER, "Below 1   ·   Oxigraph lower"),
                                (340, "#d4efea", MINT, "Above 1   ·   TripleLight lower"),
                                (678, PALE, MUTED, "Tie or unavailable ratio")):
        page.box(x, 85, 19, 17, fill)
        page.text(x + 28, 99, label, 14, ink)
    y = 118
    columns = (("First", "first_ox_over_tl"), ("Second", "second_ox_over_tl"), ("Warm", "ox_over_tl"),
               ("Total", "sum_6_ox_over_tl"))
    for suite in sections:
        keys = list(d.ROWS[suite])
        indexed = {(r["pair"], r["label"]): r for r in pairs if r["suite"] == suite}
        page.box(26, y, 1108, 31, INK)
        page.text(38, y + 21, suite, 15, "#ffffff", bold=True)
        for trial, left in ((1, 145), (2, 648)):
            who = "TripleLight" if trial == 1 else "Oxigraph"
            page.text(left + 232, y + 21, f"Pair {trial}   ·   {who} starts first", 14, "#ffffff", "middle", True)
            for i, (phase, key) in enumerate(columns):
                x = left + 117*i
                page.text(x + 55, y + 54, phase, 14, MUTED, "middle", True)
                selected = []
                for n, label in enumerate(keys):
                    top = y + 63 + 31*n
                    if trial == 1 and i == 0:
                        page.text(38, top + 19, label, 14, INK, bold=True)
                    v = indexed[trial, label][key]
                    if v is not None:
                        selected.append(v)
                    fill, ink = (PALE, MUTED)
                    if v and v != 1:
                        fill, ink = ("#d4efea", MINT) if v > 1 else ("#fbe6cc", AMBER)
                    page.box(x, top, 110, 28, fill)
                    shown = "—" if v is None else f"{v:.2f}"
                    if v and v != 1 and shown == "1.00":
                        shown = ">1" if v > 1 else "<1"
                    page.text(x + 55, top + 19, shown, 14, ink, "middle", True)
                bottom = y + 88 + 31 * len(keys)
                lower = sum(v < 1 for v in selected)
                page.text(x + 55, bottom, f"{lower} / {len(selected)}", 14, INK, "middle", True)
        page.text(38, bottom, "Below 1", 14, INK, bold=True)
        y = bottom + 34
    page.text(35, y + 4, "First calls follow the graph check. Pages were left in place. Ratios require a fully matched label and two positive times.", 14, MUTED)
    return page.finish()
