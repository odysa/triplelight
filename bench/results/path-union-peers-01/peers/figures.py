"""Deterministic, dependency-free SVGs from the independently checked paired results."""

from html import escape
from math import log10
from summary import ARMS, ROWS, LABELS

INK = "#112e40"
MUTED = "#436071"
GRID = "#cddbe2"
COLOR = {"S": "#4c5e73", "U": "#70569d", "A": "#007564", "O": "#b14318"}
ARM = {"S": "Stock", "U": "Disabled", "A": "Adaptive", "O": "Oxigraph"}
APIS = (("http", "HTTP"), ("owned", "Embedded Rust"))
GRAPHS = {"small": "835 triples", "expanded": "6,547 triples"}


class Canvas:
    def __init__(self, w, h, title, note):
        self.parts = [
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-labelledby="t d">',
            f'<title id="t">{escape(title)}</title><desc id="d">{escape(note)}</desc>',
            '<g font-family="Arial, Helvetica, sans-serif" style="font-variant-numeric:tabular-nums">',
        ]
        self.rect(0, 0, w, h, "white")
        self.rect(34, 25, 44, 5, COLOR["A"])
        self.text(34, 68, title, 31, INK, 700)
        self.text(34, 98, note, 18, MUTED)

    def rect(self, x, y, w, h, c):
        self.parts.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{c}"/>')

    def text(self, x, y, t, size=16, c=INK, weight=400, align="start"):
        self.parts.append(
            f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" fill="{c}" text-anchor="{align}">{escape(str(t))}</text>'
        )

    def point(self, x, y, c):
        self.parts.append(
            f'<circle cx="{x:.2f}" cy="{y}" fill="{c}" r="6.3" stroke="white" stroke-width="1.2"/>'
        )

    def finish(self):
        return "\n".join([*self.parts, "</g>", "</svg>", ""])


def throughput(panels):
    v = Canvas(
        1410,
        867,
        "Positive-return paths on two synthetic graphs",
        "Serial queries per second on a shared logarithmic scale. Higher rates indicate shorter measured service time.",
    )
    v.text(34, 172, "Graph and pass", 16, MUTED, 700)
    v.text(191, 172, "Configuration", 16, MUTED, 700)
    for i, (_, title) in enumerate(APIS):
        x = 366 + 521 * i
        v.text(x, 138, title, 21, INK, 700)
        v.text(x + 364, 172, "QPS", 15, MUTED, 700, "end")
        v.text(x + 433, 172, "O / A", 15, MUTED, 700, "middle")
        for k, tag in enumerate(("50", "500", "5k", "50k")):
            v.text(x + 90 * k, 172, tag, 15, MUTED, 400, "middle")
    for n, (graph, phase) in enumerate(ROWS):
        top = 186 + 141 * n
        v.rect(23, top, 1364, 137, "#f2f6f8" if n % 2 == 0 else "#fbfcfd")
        v.rect(23, top, 1364, 1, GRID)
        v.text(34, top + 46, graph.title(), 20, INK, 700)
        v.text(34, top + 71, GRAPHS[graph], 16, MUTED)
        v.text(34, top + 102, phase.title(), 17, INK, 700)
        for j, arm in enumerate(ARMS):
            y = top + 26 + 30 * j
            v.text(191, y, arm, 17, COLOR[arm], 700)
            v.text(220, y, ARM[arm], 17, INK, 500)
        for i, (api, _) in enumerate(APIS):
            x = 366 + 521 * i
            view = panels[graph, api, phase]
            for k in range(4):
                v.rect(x + 90 * k, top + 10, 1, 116, GRID)
            for j, arm in enumerate(ARMS):
                y = top + 26 + 30 * j
                value = view["q"][arm]["serial_qps"]
                if not 50 <= value <= 50000:
                    raise ValueError("QPS scale")
                v.rect(x, y - 6, 270, 1, GRID)
                v.point(x + 90 * log10(value / 50), y - 6, COLOR[arm])
                v.text(x + 364, y, f"{value:,.1f}", 17, COLOR[arm], 700, "end")
            gm = view["comparison"]["OA"]["block_gm"]
            v.text(x + 433, top + 76, f"{gm:.2f}×", 22, INK, 700, "middle")
    v.text(
        34,
        781,
        "O / A is the geometric mean of Oxigraph time divided by adaptive time across 12 paired blocks of 11 queries.",
        18,
        INK,
        600,
    )
    v.text(
        34,
        811,
        "QPS uses total time. HTTP includes the response. Rust consumes owned rows before serialization. U and A share a patched build.",
        17,
        MUTED,
    )
    v.text(
        34,
        839,
        "Exploratory Mac run with background activity. The first pass follows a count check. File cache state was uncontrolled.",
        17,
        MUTED,
    )
    return v.finish()


def increment(panels):
    v = Canvas(
        1280,
        754,
        "Where did adaptive execution help?",
        "Disabled time / adaptive time by query. Orange cells below 1 indicate a regression with the same patched binary.",
    )
    v.text(36, 205, "Query label", 17, MUTED, 700)
    for j, (api, title) in enumerate(APIS):
        x = 220 + 519 * j
        v.text(x + 247, 139, title, 21, INK, 700, "middle")
        for i, graph in enumerate(GRAPHS):
            v.text(x + 125 + 250 * i, 174, graph.title() + " graph", 17, INK, 700, "middle")
        for k, (graph, phase) in enumerate(ROWS):
            v.text(x + 62 + 125 * k, 205, phase.title(), 16, MUTED, 500, "middle")
            report = panels[graph, api, phase]["comparison"]["UA"]
            for n, name in enumerate(LABELS):
                top = 218 + 37 * n
                ratio = report["labels"][name]["block_gm"]
                if ratio < 1:
                    fill, ink = "#ffd7bd", "#7e2f13"
                elif ratio < 1.25:
                    fill, ink = "#ecf3f4", INK
                elif ratio < 2:
                    fill, ink = "#cae9e3", INK
                elif ratio < 5:
                    fill, ink = "#8ccfc3", INK
                elif ratio < 10:
                    fill, ink = "#216f69", "white"
                else:
                    fill, ink = "#104b46", "white"
                v.rect(x + k * 125, top, 122, 34, fill)
                v.text(
                    x + 61 + k * 125,
                    top + 23,
                    f"{ratio:.2f}×",
                    17,
                    ink,
                    700 if ratio < 1 else 500,
                    "middle",
                )
    for n, name in enumerate(LABELS):
        v.text(36, 241 + 37 * n, name, 17, INK, 600)
    v.text(
        36,
        663,
        "Each cell is a geometric mean of 12 matched time ratios. Deeper teal indicates larger time ratios.",
        18,
        INK,
        600,
    )
    v.text(
        36,
        693,
        "Small has 835 triples and expanded has 6,547. Each pass follows a count gate. Both HTTP and owned Rust are single-client.",
        17,
        MUTED,
    )
    v.text(
        36,
        721,
        "The graphs and templates are synthetic. OS background activity and uncontrolled caches limit interpretation.",
        17,
        MUTED,
    )
    return v.finish()
