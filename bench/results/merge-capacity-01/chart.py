"""A common log scale for 192 matched observations. Horizontal position is always the block."""

from html import escape
from math import log2
from xml.etree import ElementTree

import protocol as p


INK = "#122337"
SOFT = "#40536A"
PANEL = [
    ("active",  "Active",   "types4", "Feature7", "#08559A"),
    ("heldout", "Held out", "types4", "Feature3", "#AA3A0F"),
    ("bypass",  "Bypass",   "types3", "Feature7", "#445368"),
]
TITLE = "How the earlier filter affects the next query"
DESCRIPTION = (
    "First-target Rust ID time with the earlier filter enabled divided by time with it disabled. "
    "Left to right, 162, 163 and 164 MiB, then the last ratio divided by the first. "
    "Points follow the 16 blocks in order. The dashed line is parity, the solid line is the "
    "geometric mean. Active and held-out ratios rise in all 16 blocks between 162 and 164 MiB. "
    "Bypass shows no comparable rise. The held-out mean is slightly above parity even at 162 MiB. "
    "Data for all points are in sensitivity.tsv."
)


def ratio_y(top, ratio):
    p.check(0.30 < ratio < 4.25, "chart would clip a ratio")
    return top + 162*log2(4.25/ratio)/log2(4.25/0.30)


def block_x(left, block):
    return left + 10 + block*14.5


class Canvas:
    def __init__(self):
        self.elements = [
            '<svg xmlns="http://www.w3.org/2000/svg" width="1232" height="970" viewBox="0 0 1232 970" '
            'role="img" aria-labelledby="title description">',
            f'<title id="title">{TITLE}</title>', f'<desc id="description">{DESCRIPTION}</desc>',
            '<rect width="1232" height="970" fill="#ffffff"/>',
            '<g font-family="Arial, Helvetica, sans-serif" font-variant="tabular-nums">',
        ]

    def text(self, x, y, label, size=18, fill=INK, anchor="start", bold=False):
        weight = 700 if bold else 400
        self.elements.append(f'<text x="{x:.2f}" y="{y:.2f}" font-size="{size}" fill="{fill}" '
                             f'text-anchor="{anchor}" font-weight="{weight}">{escape(str(label))}</text>')

    def line(self, left, right, y, fill, width=1, dashed=False):
        style = ' stroke-dasharray="5 5"' if dashed else ''
        self.elements.append(f'<path d="M{left:.2f} {y:.2f} H{right:.2f}" stroke="{fill}" '
                             f'stroke-width="{width}"{style}/>')

    def marker(self, x, y, index, fill, block, value):
        shape = (
            f'circle cx="{x:.2f}" cy="{y:.2f}" r="5.4"',
            f'path d="M{x:.2f} {y-6.5:.2f} l6.5 6.5 -6.5 6.5 -6.5 -6.5 Z"',
            f'rect x="{x-4.9:.2f}" y="{y-4.9:.2f}" width="9.8" height="9.8"',
        )[index]
        tag = shape.split()[0]
        self.elements.append(f'<{shape} data-block="{block}" fill="{fill}" stroke="#ffffff" stroke-width="1.3">'
                             f'<title>Block {block}, ratio {value:.6f}</title></{tag}>')

    def finish(self):
        data = ("\n".join(self.elements+["</g>", "</svg>"])+"\n").encode()
        doc = ElementTree.fromstring(data)
        p.check(len(doc.findall(".//*[@data-block]")) == 192, "chart coverage")
        return data


def figure(data):
    values = {(r["panel"], r["cache_mb"]): r for r in data["contrasts"] if r["measure"] == "target"}
    for row in data["crossings"]:
        panel, _, measure = row["numerator"]
        if measure == "target":
            values[panel, None] = row
    p.check(len(values) == 12, "plot cells")
    chart = Canvas()
    chart.text(25, 45, TITLE, 34, bold=True)
    chart.text(26, 78, "FO/OO divides target time after Fence by target time after Off. The target itself always uses Off.",
               20, SOFT)
    chart.elements.append('<rect x="953" y="96" width="266" height="783" fill="#EDF2F7"/>')
    chart.text(563, 121, "First target   ·   FO/OO time ratio", 21, anchor="middle", bold=True)
    chart.line(182, 943, 132, "#9EADBC")
    chart.text(1086, 121, "Interaction", 21, anchor="middle", bold=True)
    chart.line(963, 1209, 132, "#9EADBC")
    captions = ["162 MiB", "163 MiB", "164 MiB", "164 ÷ 162"]
    for j, caption in enumerate(captions):
        chart.text(305+j*260.5, 161, caption, 22, anchor="middle", bold=True)
    for i, (panel, label, prior, target, fill) in enumerate(PANEL):
        top = 210+234*i
        chart.text(22, top+55, label, 22, fill, bold=True)
        chart.text(22, top+83, prior+" →", 18, SOFT)
        chart.text(22, top+106, target, 18, SOFT)
        for tick in (0.5, 1, 2, 4):
            chart.text(171, ratio_y(top, tick)+5, f"{tick:g}×", 16, SOFT, "end", tick == 1)
        for j, cap in enumerate((*p.CAPACITIES, None)):
            left = 186+260.5*j
            right = left+237.5
            cell = values[panel, cap]
            title = f"{label}, {captions[j]}, geometric mean {cell['ratio']:.5f}, {cell['losses']} above one"
            chart.elements.append(f'<g role="group" aria-label="{title}">')
            chart.text(left, top-13, f'{cell["ratio"]:.3f}×', 21, fill, bold=True)
            chart.text(right, top-13, f'{cell["losses"]} of 16 above 1', 16, SOFT, "end")
            for tick in (0.5, 1, 2, 4):
                chart.line(left, right, ratio_y(top, tick), "#48586A" if tick == 1 else "#C7D2DD",
                           1.7 if tick == 1 else 1, tick == 1)
            chart.line(left, right, ratio_y(top, cell["ratio"]), fill, 2.7)
            for block, value in enumerate(cell["by_block"]):
                x, y = block_x(left, block), ratio_y(top, value)
                chart.marker(x, y, i, fill, block, value)
                if i == 0 and block == 4 and j in (0, 3):
                    chart.text(x+12, y+5, f"{value:.3f}×", 16, fill, bold=True)
            if i == 2:
                for block in (0, 4, 8, 12, 15):
                    chart.text(block_x(left, block), top+187, block, 16, SOFT, "middle")
            chart.elements.append("</g>")
        if i != 2:
            chart.line(22, 1219, top+177, "#BDC9D5")
    chart.text(24, 899, "Each mark is a matched block, ordered 0–15. The solid line shows the geometric mean. The dashed line marks parity.",
               18, INK)
    chart.text(24, 927, "All panels share a log scale. Above 1 on the left means a slower target after Fence. On the right it means the ratio grew.",
               18, SOFT)
    chart.text(24, 955, "The interaction divides 164 MiB by 162 MiB within each block. Counts describe the 16 observed blocks.",
               18, SOFT)
    return chart.finish()
