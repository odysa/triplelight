"""Draw a paired comparison using only the regenerated label and search tables."""

import csv
from html import escape
from packet import check

INK = "#132f40"
SECONDARY = "#415b70"
PASSES = (("http", "first"), ("http", "repeat"), ("ids", "first"), ("ids", "repeat"))


def rows(tables):
    groups = {}
    for r in csv.DictReader(tables["footprint"].splitlines(), delimiter="\t"):
        if r["cohort"] != "ordinary":
            continue
        key = r["profile"], r["case"]
        values = tuple(int(r[k]) for k in ("n", "I_search", "T_search"))
        check(groups.setdefault(key, values) == values, "unexpected API-specific array sizes")
    ratios = {}
    for r in csv.DictReader(tables["labels"].splitlines(), delimiter="\t"):
        if r["clock"] == "wall_ns":
            continue
        ratios[r["profile"], r["case"], r["api"], r["pass"]] = float(r["IT"])
    check(len(groups) == 22 and len(ratios) == 88, "label coverage")
    return [
        (g, q, *vals, [ratios[g, q, api, phase] for api, phase in PASSES])
        for (g, q), vals in groups.items()
    ]


def render(tables):
    points = rows(tables)
    smaller = [values for g, name, n, i, t, values in points if t < i]
    slower = sum(r < 1 for values in smaller for r in values)
    check((len(smaller), slower) == (12, 36), "incident comparison count")
    out = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="1190" height="1108" viewBox="0 0 1190 1108" role="img" aria-labelledby="t d">',
        '<title id="t">Do smaller search arrays make queries faster?</title>',
        '<desc id="d">Measured I and T search-array bytes and 88 native time ratios. With smaller arrays T was slower than I in 36 of 48 cells.</desc>',
        '<g font-family="Arial, Helvetica, sans-serif" style="font-variant-numeric:tabular-nums">',
    ]

    def txt(x, y, label, size=16, color=INK, weight=400, align="start"):
        out.append(
            f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" font-weight="{weight}" text-anchor="{align}">{escape(str(label))}</text>'
        )

    def rect(x, y, w, h, color):
        out.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{color}"/>')

    rect(0, 0, 1190, 1108, "#ffffff")
    txt(28, 50, "Do smaller search arrays make queries faster?", 31, INK, 700)
    txt(
        28,
        82,
        "I uses raw IDs. T compresses IDs and reuses the hierarchy for output. Ratios above one favor T.",
        19,
        SECONDARY,
    )
    rect(28, 101, 1130, 1, "#b3c4cc")
    txt(450, 130, "Search arrays in bytes", 18, INK, 700, "middle")
    txt(776, 130, "HTTP time  I / T", 18, INK, 700, "middle")
    txt(1030, 130, "Rust ID time  I / T", 18, INK, 700, "middle")
    txt(30, 161, "Query label", 16, SECONDARY, 700)
    for x, name in ((273, "Candidates"), (387, "I"), (491, "T"), (607, "Change")):
        txt(x, 161, name, 16, SECONDARY, 700, "end")
    centers = (715, 837, 969, 1091)
    for x, (_, phase) in zip(centers, PASSES, strict=True):
        txt(x, 161, phase.title(), 16, SECONDARY, 700, "middle")
    for k, (g, label, n, i, t, values) in enumerate(points):
        y = 175 + 415 * (k // 11)
        if k % 11 == 0:
            rect(28, y, 1130, 34, "#e3ecf0")
            name = "Small graph  /  835 triples" if g == "small" else "Expanded graph  /  6,547 triples"
            txt(39, y + 23, name, 17, INK, 700)
        y += 38 + 33 * (k % 11)
        if k % 2:
            rect(28, y, 608, 31, "#f4f7f9")
        txt(38, y + 21, label, 16, INK, 600)
        for x, v in ((273, n), (387, i), (491, t)):
            txt(x, y + 21, f"{v:,}", 16, INK, 400, "end")
        change = f"{(t / i - 1):+.1%}" if i else "—"
        txt(607, y + 21, change, 16, INK, 600, "end")
        for x, v in zip(centers, values, strict=True):
            bgcolor, fg = ("#d3efe7", "#095947") if v > 1 else ("#fae0cf", "#843512")
            rect(x - 59, y, 117, 31, bgcolor)
            txt(x, y + 21, f"{v:.3f}", 16, fg, 600, "middle")
    txt(
        28,
        1030,
        "On the 12 graph and query pairs with smaller arrays, T ran slower in 36 of 48 comparisons.",
        19,
        INK,
        700,
    )
    txt(
        28,
        1060,
        "Each time ratio summarizes 18 paired blocks. Array charges exclude output and process overhead.",
        17,
        SECONDARY,
    )
    txt(
        28,
        1086,
        "Exploratory synthetic results. Background activity and uncontrolled caches limit interpretation.",
        17,
        SECONDARY,
    )
    return "\n".join([*out, "</g>", "</svg>", ""])
