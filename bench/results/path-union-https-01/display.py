"""Reproduce the side-by-side chart and comparison tables from the verified HTTPS readings."""

from collections import Counter
import csv
from decimal import Decimal
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from binding_io import HERE, PAIRS, require

API = {"ids": "Rust IDs", "http": "HTTP"}
PASSES = [(a, p) for a in API for p in ("first", "repeat")]
SHAPE = {"KG": "fan", "GH": "nested", "GE": "nested"}


def read(pair, name):
    with (HERE / pair / (name + ".tsv")).open(encoding="utf-8", newline="") as stream:
        yield from csv.DictReader(stream, delimiter="\t")


def study(pair):
    return {((v["profile"], v["api"], v["pass"]), v["ref"] + v["arm"]): v
            for v in read(pair, "contrasts")}


def speed(row):
    return Decimal(row["ref_over_arm_gm"])


def chart(tables):
    svg = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="1152" height="684" viewBox="0 0 1152 684" '
        'role="img" aria-labelledby="title desc">',
        '<title id="title">Three independent HTTPS crossovers</title>',
        '<desc id="desc">Left, reference time divided by tested time on a challenging synthetic graph. '
        'Right, percent change in ordinary query time. Each row compares only its named pair.</desc>',
        '<rect width="1152" height="684" rx="12" fill="#f6f9fc"/>',
        '<g font-family="system-ui, sans-serif">',
    ]

    def text(x, y, value, size=16, weight=500, anchor="middle", ink="#14334d"):
        svg.append(f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" fill="{ink}" '
                   f'text-anchor="{anchor}">{value}</text>')

    def rect(x, y, width, height, color):
        svg.append(f'<rect x="{x}" y="{y}" width="{width}" height="{height}" fill="{color}" rx="2"/>')

    text(24, 34, "HTTPS synthetic paths", 24, 740, "start")
    text(1128, 34, "Reference / candidate   ·   eight paired blocks per row", 16, 490, "end")
    text(460, 77, "Fan or nested time ratio", 19, 690)
    text(909, 77, "Ordinary time change", 19, 690)
    text(24, 111, "Pair", 15, 660, "start")
    text(118, 111, "Interface", 15, 660, "start")
    text(650, 111, "Losses", 15, 660)
    text(1088, 111, "Losses", 15, 660)
    for tick in (1, 5, 10, 14):
        text(278 + tick * 19, 111, f"{tick}×", 14)
    for tick in (-8, -4, 0, 4, 8):
        text(842 + tick * 15, 111, f"{tick}%", 14)
    for i, pair in enumerate(PAIRS):
        y = 123 + i * 164
        rect(12, y, 1128, 154, "#ffffff" if i != 1 else "#eaf1f7")
        for tick in (1, 5, 10, 14):
            rect(278 + tick * 19, y + 9, 1, 136, "#6b8190" if tick == 1 else "#d7e3ec")
        for tick in (-8, -4, 0, 4, 8):
            rect(842 + tick * 15, y + 9, 1, 136, "#617888" if not tick else "#d7e3ec")
        text(58, y + 69, pair[0] + " / " + pair[1], 20, 720)
        text(58, y + 92, SHAPE[pair], 15, 500)
        for j, (api, phase) in enumerate(PASSES):
            center = y + 24 + 35 * j
            left, right = (tables[pair][(name, api, phase), pair] for name in (SHAPE[pair], "ordinary"))
            ratio, pct = speed(left), Decimal(right["change_pct"])
            require(1 < ratio <= 14 and abs(pct) < 8, "chart range")
            text(118, center + 5, f"{API[api]}  {phase}", 15, 510, "start")
            rect(297, center - 8, f"{(ratio - 1) * 19:.2f}", 16, "#14688b")
            text(606, center + 5, f"{ratio:.2f}×", 16, 660, "end")
            ink = "#b6470d" if pct > 0 else "#006985"
            rect(f"{842 + min(0, pct) * 15:.2f}", center - 8, f"{abs(pct) * 15:.2f}", 16, ink)
            text(1043, center + 5, f"{pct:+.2f}%", 16, 660, "end", ink)
            for x, row in ((650, left), (1088, right)):
                text(x, center + 5, row["slower_cases"] + "/" + row["cases"], 15, 590)
    text(24, 643, "Blue favors the candidate. Orange marks a slowdown. Losses count queries with longer candidate time.",
         15, 490, "start")
    text(24, 666, "Each pair ran separately. Compare within a row. The left and right scales use different units.",
         15, 490, "start")
    svg.extend(["</g>", "</svg>"])
    return ("\n".join(svg) + "\n").encode()


def overview(tables):
    lines = [
        "# HTTPS crossover measurements",
        "",
        "All ratios below divide left-arm time by right-arm time. Above 1× favors the right arm. "
        "Each [registered session](../path-union-https-trial-01/README.md) has its own baseline observations.",
        "",
        "![Side-by-side time ratios, ordinary time changes and loss counts](overview.svg)",
        "",
        "## Enabled search",
        "",
        "A case comparison fixes query, interface and pass across eight paired blocks. The request column "
        "counts individual pairwise losses. The block column compares the sum of native times across the "
        "profile. See each case and stratum file for all regressions.",
        "",
        "| Pair | Profile | Interface | Pass | Ratio | Time change | Cases lost | Requests lost | Blocks lost |",
        "|---|---|---|---|---:|---:|---:|---:|---:|",
    ]
    for pair in PAIRS:
        for profile in (SHAPE[pair], "ordinary"):
            for api, phase in PASSES:
                x = tables[pair][(profile, api, phase), pair]
                lines.append(f"| {pair[0]}/{pair[1]} | {profile} | {API[api]} | {phase} | {speed(x):.4f}× "
                             f"| {Decimal(x['change_pct']):+.2f}% | {x['slower_cases']}/{x['cases']} "
                             f"| {x['slower_requests']}/{x['requests']} | {x['slower_blocks']}/8 |")
    lines.extend([
        "",
        "## Same-binary controls on ordinary queries",
        "",
        "U and W use the disabled selector in the left and right builds respectively. U/left and W/right "
        "compare disabled time with enabled time within the same binary. U/W compares disabled builds.",
        "",
        "| Pair | Interface | Pass | U/left | W/right | U/W |",
        "|---|---|---|---:|---:|---:|",
    ])
    for pair in PAIRS:
        for api, phase in PASSES:
            row = ("ordinary", api, phase)
            cells = [speed(tables[pair][row, k]) for k in ("U" + pair[0], "W" + pair[1], "UW")]
            lines.append(f"| {pair[0]}/{pair[1]} | {API[api]} | {phase} | "
                         + " | ".join(f"{x:.4f}×" for x in cells) + " |")
    lines.extend([
        "",
        "## The prefix cutoff",
        "",
        "Each stratum here includes both predicate orders on the 256-child fixture. The root's active slot "
        "equals the number of ancestors on this graph. Only the G/H session tests a bounded prefix. "
        "G/E separately tests unrestricted age checks against its G.",
        "",
        "| Pair | Interface | Pass | Eight ancestors | Nine ancestors |",
        "|---|---|---|---:|---:|",
    ])
    for pair in ("GH", "GE"):
        rows = {(v["group"], v["api"], v["pass"]): v for v in read(pair, "strata")
                if v["clock"] == "native" and v["ref"] + v["arm"] == pair}
        for api, phase in PASSES:
            values = [speed(rows[g, api, phase]) for g in ("cut08", "cut09")]
            lines.append(f"| G/{pair[1]} | {API[api]} | {phase} | {values[0]:.4f}× | {values[1]:.4f}× |")
    lines.extend([
        "",
        "## Answer checks",
        "",
        "Direct coverage requires a successful 60-second Jena reference. Model-only calls have independent "
        "graph evidence and a cancelled Jena query. Slice differences are legal alternatives within direct "
        "coverage. An attempt hitting the memory limit has neither answer nor speed credit.",
        "",
        "| Pair | Interface | Assigned | Direct | Model only | Memory limit | Different slices |",
        "|---|---|---:|---:|---:|---:|---:|",
    ])
    for pair in PAIRS:
        stats = json.loads((HERE / pair / "coverage.json").read_bytes())
        for key, label in API.items():
            count = sum((Counter(profile[key]) for profile in stats.values()), Counter())
            lines.append(f"| {pair[0]}/{pair[1]} | {label} | {count['assigned']:,} | {count['direct']:,} "
                         f"| {count['model_only']} | {count['memory_limit']} | {count['different_slice']} |")
    lines.extend([
        "",
        "## Background activity",
        "",
        "Each cell shows CPU readings immediately before and after that session. One core is 100%. "
        "The samples cannot attribute variance to a particular request.",
        "",
        "| Pair | fseventsd | WindowServer | 27 busiest processes |",
        "|---|---:|---:|---:|",
    ])
    for pair in PAIRS:
        context = json.loads((HERE / pair / "record.json").read_bytes())["context"]
        samples = [context["before"][k] + "% → " + context["after"][k] + "%"
                   for k in ("fseventsd", "WindowServer", "top27")]
        lines.append(f"| {pair[0]}/{pair[1]} | " + " | ".join(samples) + " |")
    return ("\n".join(lines) + "\n").encode()


def build():
    tables = {pair: study(pair) for pair in PAIRS}
    return {"RESULTS.md": overview(tables), "overview.svg": chart(tables)}


if __name__ == "__main__":
    for name, body in build().items():
        require((HERE / name).read_bytes() == body, name + " changed")
    print("Reproduced comparison tables and chart.")
