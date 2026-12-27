"""Render the sparse COUNT figure to stdout or check the committed SVG read-only."""
import argparse
from hashlib import sha256
import json
import math
from pathlib import Path
from statistics import median
import sys
from xml.sax.saxutils import escape

HERE = Path(__file__).resolve().parent
SVG = HERE / "sparse-count.svg"
PY_HTTP = "d50bf45f1680367ea69dd8df505353e9c80ba9868b7b32a32ebd50111915e10e"
RUST = "e24de3cdad163071edf6a10f544b1eade5ea0a4b25785a919e025a0d6bfe5bef"
INTERFACES = (
    ("rust-json", "Embedded Rust", "Parse to JSON bytes"),
    ("embedded", "Embedded Python", "Call to UTF-8 bytes"),
    ("http", "Loopback HTTP", "POST to close"),
)
PHASES = ("first", "repeat")
INK, MUTED, GRID = "#102b3d", "#415b6c", "#d3dfe5"
COLORS = {"first": "#2651a2", "repeat": "#006e62"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def load(file, digest):
    raw = file.read_bytes()
    require(sha256(raw).hexdigest() == digest, f"changed {file.name}")
    return json.loads(raw)


def read_panel(folder):
    base = load(folder / "evidence.json", PY_HTTP)
    rust = load(folder / "rust.json", RUST)
    require(rust["baseline"] == PY_HTTP, "wrong Rust reference")
    refs = base["count_reference"]
    require(len(refs) == 15 and base["gate_reference"] == 53375, "fixture drift")
    completed = {}
    roster = [("embedded", 1), ("http", 1), ("http", 2), ("rust-json", 1)]
    for trial, key in zip(base["attempts"] + rust["attempts"], roster, strict=True):
        api = trial["api"]
        require((api, trial["attempt"]) == key, "attempt order")
        failed = key == ("http", 1)
        if failed:
            require(trial["failure"] == "listener ownership", "changed failure")
        starts = trial["starts"]
        for i, (s, arm) in enumerate(zip(starts, "TL OX OX TL OX TL TL OX".split(), strict=True)):
            order = "forward" if i < 4 else "reverse"
            require((s["slot"], s["block"], s["arm"], s["order"]) == (i, i//2, arm, order),
                    "assignment drift")
            require(len(s["first"]) == len(s["repeat"]) == 15, "query denominator")
            cells = [s["gate"]] + s["first"] + s["repeat"]
            if failed:
                require(s["status"] == ("failed" if i == 0 else "blocked")
                        and s["exits"] == ([0, 1] if i == 0 else [])
                        and cells == [None]*31, "unserved slots changed")
                continue
            require(s["status"] == "ok" and s["exits"] == [0, 0], "unfinished worker")
            if api == "rust-json":
                require(s["ready"] is True and s["terminal"] == "closed", "Rust closure")
            expected = [base["gate_reference"]] + (refs if i < 4 else refs[::-1])*2
            for cell, expected_count in zip(cells, expected, strict=True):
                require(type(cell) is list and len(cell) == 2 and type(cell[0]) is int and cell[0] > 0
                        and type(cell[1]) is int and cell[1] == expected_count, "invalid clock or grade")
        if not failed:
            completed[api] = starts
    return completed


def aggregate(panel):
    rows, exceptions = {}, []
    for api, _, _ in INTERFACES:
        for phase in PHASES:
            values = []
            lower = 0
            for block in range(4):
                pair = panel[api][2*block:2*block+2]
                arms = {s["arm"]: s[phase] for s in pair}
                ratios = []
                for j, (tl, ox) in enumerate(zip(arms["TL"], arms["OX"], strict=True), 1):
                    require(tl[1] == ox[1], "unmatched counts")
                    ratios.append(ox[0] / tl[0])
                    lower += tl[0] < ox[0]
                    if ox[0] < tl[0]:
                        exceptions.append((api, phase, block, pair[0]["arm"], pair[0]["order"],
                                           j, ox[0], tl[0]))
                values.append(math.prod(ratios)**(1/len(ratios)))
            rows[api, phase] = (values, lower)
    require([e[:5] for e in exceptions] == [
        ("http", "first", 1, "OX", "forward"), ("http", "first", 2, "OX", "reverse")],
        "review the exception note")
    require(sum(n for _, n in rows.values()) + len(exceptions) == 360, "pair denominator or ties")
    return rows, exceptions


def render(panel):
    rows, exceptions = aggregate(panel)
    output = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="804" '
        'viewBox="0 0 1200 804" role="img" aria-labelledby="title detail">',
        '<title id="title">Sparse COUNT query times by interface and sweep</title>',
    ]
    summary = ["Each range covers four block geometric means of 15 paired COUNT query ratios. "
               "The two sweeps share a process. Each interface measures a different clock."]
    for api, label, _ in INTERFACES:
        for phase in PHASES:
            values, lower = rows[api, phase]
            summary.append(f"{label}, {phase} sweep. Oxigraph divided by TripleLight, "
                           f"median {median(values):.2f}, range {min(values):.2f} to {max(values):.2f}. "
                           f"TripleLight took less time in {lower} of 60 pairs.")
    for _, _, block, _, order, index, ox, tl in exceptions:
        summary.append(f"First HTTP sweep, block {block}, {order} position {index}. "
                       f"Oxigraph {ox/1e6:.3f} milliseconds, TripleLight {tl/1e6:.3f} milliseconds.")
    summary.append("The initial HTTP launch failed its listener check. Only the rerun has HTTP times.")
    output += ['<desc id="detail">' + " ".join(summary) + '</desc>',
               '<rect width="1200" height="804" fill="#ffffff"/>',
               '<g font-family="Arial, Helvetica, sans-serif" fill="' + INK + '">']

    def text(x, y, value, size=18, color=INK, weight=400, anchor="start"):
        output.append(f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" '
                      f'font-weight="{weight}" text-anchor="{anchor}">{escape(value)}</text>')

    def line(x1, y1, x2, y2, color=GRID, width=1):
        output.append(f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" '
                      f'stroke="{color}" stroke-width="{width}"/>')

    def box(x, y, w, h, color):
        output.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{color}"/>')

    def mark(x, y, phase):
        color = COLORS[phase]
        if phase == "first":
            output.append(f'<circle cx="{x}" cy="{y}" r="6.5" fill="{color}"/>')
        else:
            output.append(f'<path d="M{x} {y-8}l8 8 -8 8 -8 -8z" fill="{color}"/>')

    def position(ratio):
        require(1 <= ratio <= 128, "axis overflow")
        return round(350 + 58 * math.log2(ratio), 2)

    text(36, 37, "SPARSE COUNT", 17, COLORS["repeat"], 700)
    text(1163, 37, "53,375 triples   /   15 queries   /   4 paired blocks (0–3)", 18, MUTED, 400, "end")
    text(34, 85, "Oxigraph time ÷ TripleLight time", 38, INK, 700)
    text(36, 118, "Above 1×, TripleLight took less time. The first sweep follows a graph check. "
         "The repeat uses the same process.", 19, MUTED)
    line(36, 141, 1164, 141)
    text(36, 172, "Interface", 17, MUTED, 700)
    text(244, 172, "Sweep", 17, MUTED, 700)
    text(845, 172, "Median", 17, MUTED, 700, "middle")
    text(990, 172, "Block range", 17, MUTED, 700, "middle")
    text(1122, 172, "TL lower", 17, MUTED, 700, "middle")
    box(24, 294, 1152, 110, "#f3f7f9")
    for n in range(8):
        x = 350 + 58*n
        text(x, 172, f"{2**n}×", 16, MUTED, 700, "middle")
        line(x, 184, x, 514, "#8da2ae" if n == 0 else GRID, 1.6 if n == 0 else 1)
    for y in (184, 294, 404, 514):
        line(36, y, 1164, y)
    for k, (api, label, clock) in enumerate(INTERFACES):
        center = 239 + 110*k
        text(36, center-3, label, 20, INK, 700)
        text(36, center+22, clock, 16, MUTED)
        for phase, offset in zip(PHASES, (-23, 23), strict=True):
            values, lower = rows[api, phase]
            mid = median(values)
            lo, hi = min(values), max(values)
            a, b, x = map(position, (lo, hi, mid))
            y = center + offset
            color = COLORS[phase]
            text(244, y+6, phase.title(), 18, color, 700)
            output.append("<g><title>" + escape(f"{label}, {phase}. Blocks 0–3 in order are "
                          + ", ".join(f"{v:.3f}×" for v in values)) + "</title>")
            # Keep the marker clear even when the observed spread is only a few pixels.
            line(a, y+7, b, y+7, color, 2.5)
            for edge in (a, b):
                line(edge, y+2, edge, y+12, color, 2)
            line(x, y-4, x, y+7, color, 1.7)
            mark(x, y-6, phase)
            output.append("</g>")
            text(845, y+7, f"{mid:.2f}×", 21, color, 700, "middle")
            text(990, y+6, f"{lo:.2f}–{hi:.2f}×", 18, INK, 400, "middle")
            text(1122, y+6, f"{lower} / 60", 18, INK, 700 if lower < 60 else 400, "middle")

    text(36, 544, "Each block uses the geometric mean of 15 paired time ratios. "
         "Markers show medians. Lines span the four block values.", 17, MUTED)
    text(36, 570, "Each tick doubles the ratio. The final column counts pairs in which TripleLight (TL) took less time.", 17, MUTED)

    box(24, 595, 1152, 116, "#f7f6f1")
    box(24, 595, 5, 116, "#aa6328")
    text(48, 628, "Oxigraph led in two first-sweep HTTP pairs", 21, INK, 700)
    text(48, 660, "Oxigraph started first in both blocks.", 18, MUTED)
    text(48, 686, "These observations cannot isolate an order effect.", 18, MUTED)
    text(563, 628, "Block and query position", 16, MUTED, 700)
    text(959, 628, "Oxigraph", 16, MUTED, 700, "end")
    text(1145, 628, "TripleLight", 16, MUTED, 700, "end")
    for i, (_, _, block, _, order, index, ox, tl) in enumerate(exceptions):
        y = 660 + 27*i
        text(563, y, f"Block {block}  ·  {order}  ·  #{index}", 18)
        text(959, y, f"{ox/1e6:.3f} ms", 18, INK, 700, "end")
        text(1145, y, f"{tl/1e6:.3f} ms", 18, INK, 400, "end")
    text(36, 749, "All 720 measured SELECT responses matched Jena. All 24 completed graph checks passed. "
         "HTTP times use the full rerun.", 17, MUTED)
    text(36, 777, "The first HTTP attempt failed its listener check before any call, leaving 240 SELECTs and 8 graph checks ungraded.", 17, MUTED)
    output += ["</g>", "</svg>"]
    return ("\n".join(output) + "\n").encode("utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="fail on changed data or a stale figure")
    parser.add_argument("--data", type=Path, default=HERE, help="directory of the two reviewed JSON files")
    args = parser.parse_args()
    try:
        chart = render(read_panel(args.data))
        if args.check:
            require(SVG.read_bytes() == chart, "sparse-count.svg differs from the replay")
            print("Sparse COUNT figure verified against 360 paired observations")
        else:
            sys.stdout.buffer.write(chart)
    except (OSError, ValueError) as error:
        parser.exit(1, f"chart check failed: {error}\n")


if __name__ == "__main__":
    main()
