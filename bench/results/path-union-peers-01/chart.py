"""Build the peer comparison from the regenerated timing tables."""

import csv
from itertools import product
import math
from pathlib import Path


ARMS = "OSUA"
NAMES = ("Oxigraph", "TripleLight stock", "Patch unset", "Patch adaptive")
COLORS = ("#a54700", "#455877", "#315dbd", "#007463")
SIZES = {"small": 835, "expanded": 6547}
CELLS = tuple(product(("http", "owned"), SIZES, ("first", "repeat")))


def require(ok, message):
    if not ok:
        raise ValueError(message)


def rows(folder, table):
    with (folder / (table + ".tsv")).open(encoding="utf-8", newline="") as src:
        return list(csv.DictReader(src, delimiter="\t"))


def index(records, extra):
    result = {}
    for r in records:
        key = r["api"], r["graph"], r["pass"], r[extra]
        require(key not in result, "duplicate " + extra)
        result[key] = r
    return result


def geometric(values):
    return math.exp(math.fsum(map(math.log, values)) / len(values))


def overview(folder):
    blocks = index(rows(folder, "blocks"), "block")
    totals = index((r for r in rows(folder, "latency") if r["label"] == "all"), "arm")
    ratios = index(rows(folder, "contrasts"), "pair")
    labels = index(rows(folder, "labels"), "label")
    require((len(blocks), len(totals), len(ratios), len(labels)) == (96, 32, 48, 88), "coverage")
    result = {}
    for key in CELLS:
        group = [blocks[*key, str(i)] for i in range(1, 13)]
        ns = {a: [int(r[a + "_ns"]) for r in group] for a in ARMS}
        cell = {}
        for a, values in ns.items():
            row = totals[*key, a]
            require(len(values) == 12 and min(values) > 0, "nonpositive time")
            require(int(row["sum_ns"]) == sum(values) and row["n"] == "132", "latency totals")
            for stat in (min, geometric, max):
                cell[f"{a}_{stat.__name__}_ms"] = stat(values) / 1e6
        for pair in ("OA", "OS", "OU", "SA", "UA", "SU"):
            a, b = pair
            values = [x / y for x, y in zip(ns[a], ns[b], strict=True)]
            row = ratios[*key, pair]
            wins = sum(v > 1 for v in values)
            require(wins == int(row["block_wins"]), "paired wins")
            require(abs(geometric(values) - float(row["paired_gm"])) < 5.1e-9, "paired mean")
            if pair in ("OA", "UA"):
                require(wins == 12, "block loss")
                cell[pair] = geometric(values)
        local = [float(v["UA"]) for k, v in labels.items() if k[:3] == key]
        require(len(local) == 11, "label count")
        cell["UA_label_losses"] = sum(v < 1 for v in local)
        result[key] = cell
    require([r["UA_label_losses"] for r in result.values()] == [0, 4, 1, 1, 0, 0, 0, 0], "losses")
    return result


def tsv(data):
    header = ["api", "graph", "pass", *next(iter(data.values()))]
    lines = ["\t".join(header)]
    for key, cell in data.items():
        values = [str(v) if isinstance(v, int) else f"{v:.8f}" for v in cell.values()]
        lines.append("\t".join((*key, *values)))
    return "\n".join(lines) + "\n"


def chart(data):
    ink, muted = "#152c43", "#40586b"
    svg = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1320 966" role="img" aria-labelledby="title desc">',
           '<title id="title">Service time for eleven positive-return queries</title>',
           '<desc id="desc">Two panels compare four configurations over HTTP and owned Rust. '
           'The adaptive patch had the lowest geometric mean time across all eight combinations '
           'of graph, API and pass. The overview table gives exact displayed values and ranges.</desc>',
           '<rect width="1320" height="966" fill="#ffffff"/>',
           '<g font-family="Arial, Helvetica, sans-serif" font-size="16" fill="#152c43">']

    def label(x, y, value, size=16, weight=400, color=ink, anchor="start"):
        svg.append(f'<text x="{x}" y="{y}" text-anchor="{anchor}" font-size="{size}" '
                   f'font-weight="{weight}" fill="{color}">{value}</text>')

    def mark(i, x, y):
        svg.append(f'<g transform="translate({x:.2f} {y})" fill="{COLORS[i]}">')
        svg.append(('<circle r="5"/>', '<rect x="-5" y="-5" width="10" height="10"/>',
                    '<path d="M0 -6 L6 5 H-6 Z"/>', '<path d="M0 -6 L6 0 L0 6 L-6 0 Z"/>')[i])
        svg.append('</g>')

    def pos(ms):
        require(.2 <= ms <= 200, "axis range")
        return 194 + 524 * math.log10(ms / .2) / 3

    label(22, 39, "Time per eleven-query block", 30, 700)
    label(22, 68, "Geometric means of 12 matched blocks. Lines span the observed minimum and maximum. Lower times are faster.", 18, color=muted)
    for i, x in enumerate((29, 271, 571, 816)):
        mark(i, x, 101)
        label(x + 16, 107, ARMS[i] + "   " + NAMES[i], 18, 700, COLORS[i])

    columns = (812, 902, 992, 1082, 1193, 1295)
    for api, title, top in (("http", "HTTP   /   Loopback POST through response close", 132),
                            ("owned", "Embedded Rust   /   Query through owned collection", 513)):
        svg.append(f'<rect x="16" y="{top}" width="1288" height="37" fill="#183850"/>')
        label(27, top + 25, title, 19, 700, "white")
        label(775, top + 25, "Geometric mean (ms)", 17, 700, "white")
        label(1131, top + 25, "Time ratios", 17, 700, "white")
        label(26, top + 65, "Triples / pass", 15, 700, muted)
        for ms in (.2, .5, 1, 2, 5, 10, 20, 50, 100, 200):
            label(round(pos(ms), 2), top + 65, str(ms), 15, 400, muted, "middle")
        for x, col, color in zip(columns, (*ARMS, "O/A", "U/A"), (*COLORS, muted, muted), strict=True):
            label(x, top + 65, col, 16, 700, color, "end")
        for j, (graph, phase) in enumerate(product(SIZES, ("first", "repeat"))):
            row = data[api, graph, phase]
            y = top + 110 + j * 71
            if j % 2 == 0:
                svg.append(f'<rect x="16" y="{y-35}" width="1288" height="71" fill="#f1f6fa"/>')
            label(26, y + 6, f"{SIZES[graph]:,}", 18, 700)
            label(93, y + 6, phase, 17, color=muted)
            for ms in (.2, .5, 1, 2, 5, 10, 20, 50, 100, 200):
                svg.append(f'<path d="M{pos(ms):.2f} {y-35} v71" stroke="#d2dee7"/>')
            for i, a in enumerate(ARMS):
                low, mid, high = (pos(row[f"{a}_{k}_ms"]) for k in ("min", "geometric", "max"))
                h = y + 14 * i - 21
                svg.append(f'<path d="M{low:.2f} {h} H{high:.2f}" stroke="{COLORS[i]}" stroke-width="3"/>')
                mark(i, mid, h)
            values = [row[a + "_geometric_ms"] for a in ARMS] + [row["OA"], row["UA"]]
            for i, (x, value) in enumerate(zip(columns, values, strict=True)):
                label(x, y + 6, f"{value:.3f}", 18, 700 if i >= 4 else 400, ink, "end")

    label(22, 905, "Log scale in milliseconds. Ratios above 1 favor adaptive. Compare within a row. Repeat uses the same worker.", 17, 700)
    label(22, 937, "All 4,224 timed answers matched the ARQ references. Six of 88 per-label U/A ratios fell below 1, all over HTTP.", 17, color=muted)
    return "\n".join([*svg, "</g>", "</svg>", ""])


def rebuild(folder):
    data = overview(Path(folder))
    return {"overview.tsv": tsv(data), "comparison.svg": chart(data)}
