"""Draw the two-interface Explore chart from the checked horizon tables."""
import argparse
from html import escape
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import horizons as h

INK, MUTED, RULE = "#142e42", "#425a6d", "#c3d2d6"
TL, OX, SPLIT = ("#00635c", "#ffffff"), ("#fff2e7", "#963600"), ("#e3edf3", INK)
CENTERS = (414, 537, 660, 791, 914, 1037)


def values(results):
    counts, charges = [], []
    for api in ("owned", "http"):
        for pair in (1, 2):
            cells = results[api, pair]["prefixes"]
            h.check([r["k"] for r in cells] == list(range(1, 7)), "six horizons")
            h.check(all(r["tl_lower"] + r["ox_lower"] == 20 and r["delta_ns"] > 0 for r in cells),
                    "full roster, no tied labels and positive query total")
            counts.append([r["tl_lower"] for r in cells])
            costs = [r["charged_delta_ns"] for r in cells]
            if api == "owned":
                h.check([x > 0 for x in costs] == [False] * 3 + [True] * 3 and all(costs), "Rust crossing")
                charges.append(costs)
            else:
                h.check(costs == [None] * 6, "no HTTP opening charge")
    h.check([[i + 1 for i, n in enumerate(row) if n > 10] for row in counts] ==
            [[6], [6], [4, 5, 6], [4, 5, 6]], "majority by order")
    return counts, charges


def figure(results):
    counts, charges = values(results)
    title = "BSBM Explore · Running totals from the first call"
    names = ("Rust, TripleLight first", "Rust, Oxigraph first", "HTTP, TripleLight first", "HTTP, Oxigraph first")
    desc = ["Each column sums calls from the first through the indicated call per query. "
            "Counts show how many of 20 queries took less time with TripleLight."]
    for name, row in zip(names, counts, strict=True):
        desc.append(name + ". " + ", ".join(map(str, row)) + ".")
    desc.append("Rust totals with opening and result destruction. Oxigraph minus TripleLight in milliseconds.")
    for name, row in zip(names[:2], charges, strict=True):
        desc.append(name + ". " + ", ".join(f"{n / 1e6:+.1f}" for n in row) + ".")
    desc.append("480 of 480 Explore calls matched on each interface. The separate HTTP Shapes panel "
                "matched 60 of 72. All 12 Oxigraph Q3 responses differed in numeric spelling.")
    out = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="1120" height="610" viewBox="0 0 1120 610" '
        'role="img" aria-labelledby="title description">',
        f'<title id="title">{escape(title)}</title>',
        f'<desc id="description">{escape(" ".join(desc))}</desc>',
        '<g font-family="Arial, Helvetica, sans-serif">',
        '<rect width="1120" height="610" fill="white"/>',
    ]

    def text(x, y, label, size=17, weight=400, color=INK, anchor="start"):
        out.append(f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" '
                   f'fill="{color}" text-anchor="{anchor}">{escape(label)}</text>')

    def box(x, y, w, height, fill, radius=0):
        out.append(f'<rect x="{x}" y="{y}" width="{w}" height="{height}" rx="{radius}" fill="{fill}"/>')

    def stripe(y, order, row, cost=False):
        text(211, y + 28, (h.TL, h.OX)[order], 18, 600)
        for x, n in zip(CENTERS, row, strict=True):
            score = n if cost else n - 10
            fill, color = TL if score > 0 else OX if score < 0 else SPLIT
            val = f"{n / 1e6:+.1f}".replace("-", "−") if cost else str(n)
            box(x - 59, y, 118, 42, fill, 4)
            text(x, y + 29, val, 21 if cost else 23, 700, color, "middle")

    text(24, 39, title, 28, 700)
    text(1096, 37, "480/480 matched per interface", 18, 600, MUTED, "end")
    text(24, 71, "In both orders, TripleLight has its first majority at six calls in Rust and four over HTTP.", 20)
    box(24, 89, 1072, 1, RULE)
    text(24, 119, "Queries TripleLight won on total time, out of 20", 21, 700)
    for x, w, name, style in ((585, 195, "Oxigraph leads", OX), (788, 116, "10 each", SPLIT),
                              (912, 184, "TripleLight leads", TL)):
        box(x, 97, w, 31, style[0], 4)
        text(x + w // 2, 118, name, 16, 700, style[1], "middle")

    text(24, 155, "Interface", 16, 600, MUTED)
    text(211, 155, "First engine", 16, 600, MUTED)
    for i, x in enumerate(CENTERS, 1):
        text(x, 155, f"{i} call" if i == 1 else f"{i} calls", 16, 600, MUTED, "middle")
    for i, y in enumerate((166, 213, 267, 314)):
        stripe(y, i % 2, counts[i])
    text(24, 205, "Embedded Rust", 19, 700)
    text(24, 229, "Parse to owned rows", 16, 400, MUTED)
    text(24, 306, "Loopback HTTP", 19, 700)
    text(24, 330, "POST to JSON close", 16, 400, MUTED)
    box(725, 139, 1, 217, RULE)
    box(24, 373, 1072, 1, RULE)

    text(24, 402, "Rust query time plus one open per worker and result destruction", 21, 700)
    text(24, 428, "Oxigraph minus TripleLight in ms across all 20 queries. Positive favors TripleLight.",
         17, 400, MUTED)
    text(24, 477, "Rust only", 19, 700)
    text(24, 499, "Same call counts", 16, 400, MUTED)
    stripe(441, 0, charges[0], True)
    stripe(488, 1, charges[1], True)
    box(725, 441, 1, 89, RULE)
    text(24, 552, "Query time across all 20 favors TripleLight at each length. Rust totals omit exports and exit. "
         "HTTP has no matching worker clock.", 16)
    text(24, 575, "Only columns 3 and 6 end full passes. Graph checks may warm caches. "
         "Rust opening includes fresh TripleLight statistics.", 16, 400, MUTED)
    text(24, 597, "Separate HTTP Shapes panel · 60/72 matched. All 12 Oxigraph Q3 responses "
         "differed in numeric spelling.", 16, 400, MUTED)
    return "\n".join([*out, "</g>", "</svg>", ""]).encode("utf-8")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--write", action="store_true", help="regenerate horizons.svg")
    args = cli.parse_args()
    image = figure(h.study(h.inputs()))
    target = ROOT / "horizons.svg"
    if args.write:
        target.write_bytes(image)
    h.check(target.read_bytes() == image, "horizons.svg differs from the measured prefixes")
    print("Verified 24 query-count cells and 12 Rust charge cells.")
