"""Generate the two-clock ablation figure from the verified worker sums."""

import csv
from html import escape
from pathlib import Path


def render(table):
    with table.open(encoding="ascii", newline="") as stream:
        rows = list(csv.DictReader(stream, delimiter="\t"))
    data = {(r["api"], r["arm"]): r for r in rows}
    assert len(data) == len(rows) == 12
    ink, muted = "#163245", "#455e6d"
    first, repeat, life = "#284e75", "#13a086", "#98501e"
    parts = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1080 722"'
             ' width="1080" height="722" role="img" aria-labelledby="title desc">',
             '<title id="title">Four calls and the full worker lifetime</title>',
             '<desc id="desc">Each row totals 52 workers serving thirteen pages. '
             'SEG with weighted selection took roughly twice as long in the API as weighted '
             'V5, but about 35 percent of its total worker time across all three interfaces. '
             'The scales differ.</desc>',
             '<rect width="1080" height="722" fill="#ffffff"/>',
             '<g font-family="DejaVu Sans,Arial,sans-serif">']

    def label(x, y, value, size=15, color=ink, bold=False, align="start"):
        weight = ' font-weight="bold"' if bold else ""
        parts.append(f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}"'
                     f' text-anchor="{align}"{weight}>{escape(value)}</text>')

    def rect(x, y, w, h, color):
        parts.append(f'<rect x="{x:.2f}" y="{y}" width="{w:.2f}" height="{h}" fill="{color}"/>')

    label(26, 36, "Where does the time go?", 25, bold=True)
    label(26, 63, "13 derived pages  ·  4 balanced blocks  ·  52 fresh processes per row  ·  seconds summed across processes", 16, muted)
    label(223, 103, "API time", 18, bold=True)
    rect(332, 90, 14, 14, first)
    label(353, 103, "First call", color=muted)
    rect(447, 90, 14, 14, repeat)
    label(468, 103, "Next three calls", color=muted)
    label(741, 103, "Worker lifetime", 18, bold=True)
    label(741, 126, "Startup through exit, including calls", 14, muted)
    label(223, 126, "Excludes startup and teardown", 14, muted)
    rect(705, 83, 1, 578, "#c2d1d9")
    for x0, tick, scale in [(223, 10, 11.4), (741, 40, 1.68)]:
        for t in range(4):
            x = x0 + t * tick * scale
            label(f"{x:.1f}", 153, str(t * tick), 13, muted, align="middle")
            rect(x, 161, 1, 500, "#e2e9ec")
    for index, (api, caption) in enumerate([("ids", "Embedded Rust IDs"),
                                            ("owned", "Owned Rust terms"),
                                            ("http", "Loopback HTTP")]):
        y = 183 + index * 167
        label(26, y, caption, 17, bold=True)
        for row, (arm, title) in enumerate([("VS", "V5  ·  suffix"),
                                            ("VW", "V5  ·  weighted"),
                                            ("SS", "SEG  ·  suffix"),
                                            ("SW", "SEG  ·  weighted")]):
            d = data[api, arm]
            y0 = y + 25 + row * 31
            x, z, total, lifetime = [int(d[k + "_ns"]) for k in
                                     ("first_api", "repeat_api", "total_api", "worker")]
            assert int(d["workers"]) == 52 and x + z == total
            assert 0 < total < 35_000_000_000 and total < lifetime < 140_000_000_000
            label(26, y0 + 5, title)
            rect(223, y0 - 9, x / 1e9 * 11.4, 18, first)
            rect(223 + x / 1e9 * 11.4, y0 - 9, z / 1e9 * 11.4, 18, repeat)
            label(681, y0 + 5, f"{total / 1e9:.2f}", 15, ink, True, "end")
            rect(741, y0 - 9, lifetime / 1e9 * 1.68, 18, life)
            label(1051, y0 + 5, f"{lifetime / 1e9:.2f}", 15, ink, True, "end")
    rect(26, 672, 1025, 1, "#b6c6cf")
    label(26, 701, "Each process served one first request and three repeats. Panels have different scales. Page selection was enabled.", 15, muted)
    return "\n".join([*parts, "</g>", "</svg>"])


if __name__ == "__main__":
    print(render(Path(__file__).resolve().parent.parent / "totals.tsv"))
