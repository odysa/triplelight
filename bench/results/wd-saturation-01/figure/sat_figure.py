"""Render or verify the Sat8 primary contrast from the released session projection."""

import argparse
from decimal import Decimal, localcontext
from fractions import Fraction
from hashlib import sha256
from html import escape
from math import prod
from pathlib import Path
from types import ModuleType
import os

SCHEMA = "b10453b4954a792d2ca6877bfdaf5a738d563685ee996faded583076bfee6886"
SESSIONS = "6d21172287d3ad2b6545954b70b94da4626c172ae5eff2f9cd6e0164021a86b5"
OMISSIONS = (None, "c2rpqs/143", "c2rpqs/234")
MODES = ("ids", "http")
CACHES = ("cold", "repeat")


def read_release(folder):
    """Run only the exact published validator, without adding a directory to the import path."""
    file = folder / "sat_schema.py"
    if file.is_symlink() or not file.is_file() or file.stat().st_size > 65_536:
        raise ValueError("expected a regular schema file")
    source = file.read_bytes()
    if sha256(source).hexdigest() != SCHEMA:
        raise ValueError("unrecognized Sat8 schema")
    schema = ModuleType("sat_schema")
    exec(compile(source, "sat_schema.py", "exec"), schema.__dict__)
    panel = schema.read(folder / "data" / "sessions.jsonl", SESSIONS)
    return schema.ARMS[4:6], panel


def analyze(arms, panel):
    """Use common support only. A partial run cannot reuse this figure's caption."""
    data = {}
    matches = 0
    for session in panel:
        mode = session["mode"]
        values = {}
        for event in session["samples"]:
            if event["status"] != "ok" or event["reference"] != "match":
                raise ValueError("incomplete reference support")
            values[event["case"]] = event[mode + "_ns"]
            matches += 1
        data[mode, session["cache"], session["block"], session["policy"]] = values
    if matches != 2560 or len(data) != 256:
        raise ValueError("incomplete study")

    series = {}
    crossings = []
    for mode in MODES:
        # Every adjacent cold/repeat session pair occupies one physical position.
        positions = [
            {s["position"] // 2 for s in panel if s["mode"] == mode and s["policy"] == arm} for arm in arms
        ]
        if not positions[0].isdisjoint(positions[1]):
            raise ValueError("run-position caveat disagrees with the design")
        for cache in CACHES:
            rows = {omission: [] for omission in OMISSIONS}
            for block in range(8):
                left, right = (data[mode, cache, block, arm] for arm in arms)
                for case, a in left.items():
                    b = right[case]
                    if 2 * max(a, b) > 3 * min(a, b):
                        crossings.append((mode, cache, block, case, a > b))
                for omission, ratios in rows.items():
                    totals = [sum(t for case, t in arm.items() if case != omission) for arm in (left, right)]
                    if min(totals) <= 0:
                        raise ValueError("undefined block aggregate")
                    ratios.append(Fraction(*totals))
            series[mode, cache] = rows

    if crossings != [("http", "repeat", 1, "c2rpqs/234", True)]:
        raise ValueError("crossing annotation disagrees with the data")
    return series


def decimal(value):
    return Decimal(value.numerator) / Decimal(value.denominator)


def mean(values):
    """Take the eighth root after forming the exact product."""
    if len(values) != 8:
        raise ValueError("incomplete set of block ratios")
    return decimal(prod(values)).sqrt().sqrt().sqrt()


INK, MUTED, RULE = "#132e42", "#455f73", "#cfdae1"
COLORS = {"cold": "#006c9f", "repeat": "#a24015"}


class Plot:
    def __init__(self):
        self.parts = []

    def text(self, x, y, label, size=16, *, anchor="start", weight=400, color=INK):
        self.parts.append(
            f'<text x="{x}" y="{y}" font-size="{size}" text-anchor="{anchor}" '
            f'font-weight="{weight}" fill="{color}">{escape(str(label))}</text>'
        )

    def line(self, x, y, x2, y2, color=RULE, width=1):
        self.parts.append(f'<path d="M{x} {y} L{x2} {y2}" stroke="{color}" stroke-width="{width}"/>')

    def band(self, x, y, width, height, color):
        self.parts.append(f'<rect x="{x}" y="{y}" width="{width}" height="{height}" fill="{color}"/>')

    def mark(self, x, y, cache):
        if cache == "cold":
            shape = '<circle r="5.5"/>'
        else:
            shape = '<path d="M0 -7 L7 0 L0 7 L-7 0 Z"/>'
        self.parts.append(f'<g transform="translate({x} {y})" fill="{COLORS[cache]}">{shape}</g>')

    def serialize(self, title, desc):
        return (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1240 830" width="1240" height="830" '
            'role="img" aria-labelledby="title desc">\n'
            f'<title id="title">{escape(title)}</title>\n'
            f'<desc id="desc">{escape(desc)}</desc>\n'
            '<g font-family="Arial, Helvetica, sans-serif" style="font-variant-numeric:tabular-nums">\n'
            + "\n".join(self.parts)
            + "\n</g>\n</svg>\n"
        ).encode("utf-8")


def panel(p, x, mode, heading, scope, series):
    p.text(x, 157, heading, 25, weight=700)
    p.text(x, 183, scope, 17, color=MUTED)
    p.text(x, 219, "Block", 15, color=MUTED)
    centers = {"cold": x + 440, "repeat": x + 526}
    for cache, center in centers.items():
        p.mark(center - 26, 213, cache)
        p.text(center - 14, 219, cache.capitalize(), 15, weight=700, color=COLORS[cache])

    def position(r):
        if not Fraction(85, 100) <= r <= Fraction(105, 100):
            raise ValueError("ratio outside the displayed range")
        return f"{decimal(x + 66 + (100 * r - 85) * 16):.2f}"

    for tick in (85, 90, 95, 100, 105):
        t = Fraction(tick, 100)
        tx = position(t)
        p.text(
            tx,
            219,
            f"{decimal(t):.2f}",
            15,
            anchor="middle",
            weight=700 if t == 1 else 400,
            color=INK if t == 1 else MUTED,
        )
        p.line(tx, 232, tx, 510, MUTED if t == 1 else RULE, 2 if t == 1 else 1)

    for block in range(8):
        y = 249 + block * 35
        p.text(x + 18, y + 6, block, 17, anchor="middle")
        for cache, center in centers.items():
            ratio = series[mode, cache][None][block]
            dot = position(ratio)
            py = y + (-7 if cache == "cold" else 7)
            p.line(position(Fraction(1)), py, dot, py, COLORS[cache], 2)
            p.mark(dot, py, cache)
            p.text(center, y + 6, f"{decimal(ratio):.4f}", 17, anchor="middle", color=COLORS[cache])

    p.line(x, 523, x + 564, 523)
    p.text(x, 550, "Geometric mean across eight blocks", 18, weight=700)
    for cache, center in centers.items():
        p.text(center, 550, cache.capitalize(), 16, anchor="middle", color=COLORS[cache], weight=700)

    for i, omission in enumerate(OMISSIONS):
        y = 585 + 33 * i
        if omission is None:
            p.band(x, y - 23, 564, 32, "#ebf2f7")
        label = "All 10 queries" if omission is None else f"Without {omission}"
        weight = 700 if omission is None else 400
        p.text(x + 10, y, label, 17, weight=weight)
        for cache, center in centers.items():
            value = mean(series[mode, cache][omission])
            p.text(center, y, f"{value:.5f}", 17, anchor="middle", color=COLORS[cache], weight=weight)


def render(series):
    p = Plot()
    p.band(0, 0, 1240, 830, "#ffffff")
    p.text(36, 34, "Sat8   /   10 selected WDBench queries", 15, weight=700, color=MUTED)
    p.text(1204, 34, "8 study arms   ·   2,560 reference matches", 16, anchor="end", color=MUTED)
    title = "Cumulative reserve (arm 4) and saturated full-width reserve (arm 5)"
    p.text(36, 74, title, 32, weight=700)
    p.text(
        36,
        105,
        "Each point shows arm 4’s total time for ten queries divided by arm 5’s in the same block. "
        "Below 1 favors arm 4. Above 1 favors arm 5.",
        17,
    )
    p.line(36, 124, 1204, 124)
    p.line(620, 144, 620, 660)
    panel(p, 36, "ids", "Embedded Rust", "Parse, plan, execute and visit IDs before typed export", series)
    panel(p, 640, "http", "HTTP", "Request through response", series)
    p.line(36, 675, 1204, 675)

    if not all(prod(series["http", c][None]) < 1 < prod(series["http", c]["c2rpqs/143"]) for c in CACHES):
        raise ValueError("HTTP sensitivity annotation disagrees with the data")
    note = "Omitting c2rpqs/143 moves both HTTP means from just below 1 to just above it."
    p.text(36, 707, note, 19, weight=700)
    p.text(
        36,
        736,
        "The only gap over 1.5× between arms 4 and 5 was c2rpqs/234 in HTTP repeat, block 1. "
        "Arm 4 took longer. The full results retain it.",
        16,
    )
    p.text(
        36,
        764,
        "At each cold start, no pages were resident in six store files. "
        "Repeat starts a fresh worker immediately without eviction.",
        16,
    )
    p.text(
        36,
        792,
        "The arms occupied disjoint physical positions within blocks. "
        "These observations cannot isolate the effect of changing the policy.",
        16,
    )
    desc = (
        "Each panel shows arm 4 divided by arm 5 in blocks 0 through 7. "
        "Blue circles mark cold starts. Orange diamonds mark repeats. "
        "For each start condition the table shows geometric means over all blocks "
        "using all ten queries and two separate whole-query omissions. "
        + " ".join(
            f"{label} cold {mean(series[mode, 'cold'][None]):.5f}, repeat {mean(series[mode, 'repeat'][None]):.5f}."
            for mode, label in (("ids", "Embedded"), ("http", "HTTP"))
        )
        + " "
        + note
        + " Physical run positions differ between arms."
    )
    return p.serialize(title, desc)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("release", type=Path, help="folder with sat_schema.py and data/sessions.jsonl")
    parser.add_argument("svg", type=Path, help="new SVG file, or expected file when checking")
    parser.add_argument("--check", action="store_true", help="compare bytes without writing")
    args = parser.parse_args()
    with localcontext() as ctx:
        ctx.prec = 50
        image = render(analyze(*read_release(args.release)))
    if not args.check:
        os.umask(0o077)
        with args.svg.open("xb") as dest:
            dest.write(image)
    if args.svg.is_symlink() or not args.svg.is_file() or args.svg.read_bytes() != image:
        raise ValueError("Sat8 figure drift")
    print(sha256(image).hexdigest(), "Sat8 SVG")


if __name__ == "__main__":
    main()
