"""Rebuild the grouped-count chart from checked request and process receipts."""

import argparse
from html import escape
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from evidence import checked, comparisons

INK, GRAY, RULE = "#102D40", "#405667", "#CFDBE1"
TEAL, BLUE = "#00665E", "#275D94"


def label(x, y, content, size=19, color=INK, weight=400, anchor="start"):
    return (f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" '
            f'font-weight="{weight}" text-anchor="{anchor}">{escape(content)}</text>')
ORANGE = "#9C491B"
MODES = {"ids": "Rust IDs", "owned": "Rust owned", "http": "HTTP"}


def rows(tables):
    observed = {}
    for row in comparisons(tables):
        if (row["study"], row["base"], row["arm"]) != ("cost", "replay", "mirror"):
            continue
        key = int(row["scale"]), row["mode"], row["sweep"]
        if key in observed or row["shared"] != 40 or row["assigned"] != 40:
            raise ValueError(f"Incomplete comparison {key}")
        observed[key] = row
    blocks = sum(row["better_blocks"] for row in observed.values())
    slower = sum(row["slower_slots"] for row in observed.values())
    if (blocks, slower) != (120, 9):
        raise ValueError("Check the block and slot totals before regenerating the caption")
    for scale in (100000, 1000000):
        for mode, name in MODES.items():
            first = observed.pop((scale, mode, "first"))
            repeat = observed.pop((scale, mode, "repeat"))
            if repeat["process_ratio"] != first["process_ratio"]:
                raise ValueError("The two sweeps must share a process window")
            yield name, first["service_ratio"], repeat["service_ratio"], first["process_ratio"]
    if observed:
        raise ValueError("Unexpected comparison")


def chart(tables):
    """Each shape uses a separate y-offset, even if the ratios coincide."""
    def position(value):
        if not 0.90 <= value <= 1.60:
            raise ValueError(f"Reconsider the axis limits for {value}")
        return 294 + round(620 * (value - 1), 2)

    title = "Grouped counts with one ranked list"
    detail = "SP²Bench Q4 variants  ·  Replay time divided by mirror time  ·  Above 1 favors mirror"
    out = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="1068" height="662" viewBox="0 0 1068 662" '
        'role="img" aria-labelledby="title description">',
        f'<title id="title">{title}</title>',
        f'<desc id="description">{detail}. Circles show first requests, squares show repeat '
        'requests and diamonds cover both sweeps including process overhead.</desc>',
        '<g font-family="Arial, Helvetica, sans-serif">',
        '<rect width="1068" height="662" rx="15" fill="#FAFCFD"/>',
        label(28, 44, title, 30, INK, 700),
        label(28, 76, detail, 20, GRAY),
        f'<path d="M28 100H1040" stroke="{RULE}" stroke-width="2"/>',
        label(28, 138, "Scale", 17, GRAY, 600),
        label(116, 138, "Mode", 17, GRAY, 600),
    ]
    columns = ((810, TEAL, "First"), (914, BLUE, "Repeat"), (1040, ORANGE, "Process"))
    for x, color, name in columns:
        out.append(label(x, 138, name, 18, color, 700, "end"))
    for step in range(7):
        tick = 1 + step / 10
        x = position(tick)
        color = GRAY if step == 0 else RULE
        out += [
            label(x, 138, f"{tick:.1f}", 16, GRAY, 500, "middle"),
            f'<path d="M{x} 154V563" stroke="{color}"/>',
        ]
    for i, (mode, *values) in enumerate(rows(tables)):
        y = 184 + 66 * i + 18 * (i // 3)
        if i in (0, 3):
            out.append(label(28, y + 6, "100k" if i == 0 else "1M", 19, INK, 700))
        out.append(label(116, y + 6, mode, 18, INK, 600))
        for j, ((x, color, _), value) in enumerate(zip(columns, values, strict=True)):
            cx = position(value)
            cy = y + 14 * (j - 1)
            out += [
                f'<path d="M294 {cy}H{cx}" stroke="{color}" stroke-opacity=".65" stroke-width="2.5"/>',
                (
                    f'<circle cx="{cx}" cy="{cy}" r="5.5" fill="{color}"/>',
                    f'<rect x="{cx - 5}" y="{cy - 5}" width="10" height="10" fill="{color}"/>',
                    f'<path d="M{cx} {cy - 7}l7 7-7 7-7-7z" fill="{color}"/>',
                )[j],
                label(x, y + 6, f"{value:.3f}×", 19, color, 600, "end"),
            ]
    out += [
        f'<path d="M28 358H1040M28 582H1040" stroke="{RULE}" stroke-width="2"/>',
        label(28, 610, "Circles and squares show 40 calls per sweep. Diamonds include both sweeps and process overhead.", 18, GRAY),
        label(28, 637, "Mirror won all 120 four-query blocks. Replay was faster on 9 of the 480 individual calls.", 18, GRAY),
        "</g>",
        "</svg>",
        "",
    ]
    return "\n".join(out).encode("utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    target = Path(__file__).with_name("comparison.svg")
    _, tables = checked()
    image = chart(tables)
    if args.write:
        target.write_bytes(image)
    elif target.read_bytes() != image:
        raise SystemExit("Stale grouped comparison figure")
