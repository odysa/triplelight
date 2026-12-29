"""Replay the WDBench readiness and request contrasts from four public TSVs."""

import argparse
from collections import Counter, defaultdict
import csv
from decimal import Decimal, localcontext
from hashlib import sha256
import io
from itertools import product
from pathlib import Path
import sys
from xml.sax.saxutils import escape

HERE = Path(__file__).resolve().parent
PINS = {
    "services": "57cec7d0c7569d6b740aa78774fa9f84d6f3e52d2cd8ab6c18fc7bb1bccedf46",
    "workers": "50137bc1f221d149c231a666f80714009319a8c620b9c4c3dc3a2e8d3cc59b9c",
    "passes": "3d6f80cfc06796393b61a82ab9cc6d6b4bb6913643db4759e5c6adaa5f9f11f0",
    "calls": "04c837cce96f5fa3523b470b1fd99035176c9042503da628a45de7b818e57711",
}
SIZES = {"mini": 36, "counts": 280}
APIS = {"embedded": "Rust terms", "http": "HTTP"}
STARTS = ("cold", "reopen")
PASSES = ("fresh", "repeat")
BLOCKS = range(6)
CELLS = tuple(product(SIZES, APIS, STARTS, PASSES))


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def rows(directory, name):
    raw = (directory / "receipts" / (name + ".tsv")).read_bytes()
    require(sha256(raw).hexdigest() == PINS[name], f"unrecognized {name}.tsv")
    return csv.DictReader(io.StringIO(raw.decode("ascii")), delimiter="\t")


def reduce(directory):
    jobs = {}
    for row in rows(directory, "services"):
        require(row["rc"] == "0", "failed assignment")
        jobs[int(row["job"])] = row["suite"], int(row["block"]), row["arm"]
    require(set(jobs.values()) == set(product(SIZES, BLOCKS, "SOR")), "job coverage")

    workers, ready = {}, {}
    for row in rows(directory, "workers"):
        suite, block, arm = jobs[int(row["job"])]
        key = suite, row["api"], row["condition"], block, arm
        workers[int(row["worker"])] = key
        ready[key] = int(row["ready_after_ns"])
    require(set(ready) == set(product(SIZES, APIS, STARTS, BLOCKS, "SOR")), "worker coverage")

    # Sum integer nanoseconds from individual calls. The separate pass ledger must agree.
    expected, actual, labels = {}, Counter(), defaultdict(list)
    for row in rows(directory, "passes"):
        worker, sweep = int(row["worker"]), PASSES.index(row["sweep"])
        size = SIZES[workers[worker][0]]
        require(all(int(row[k]) == size for k in ("calls", "ok", "verified")), "pass grade")
        expected[worker, sweep] = int(row["elapsed_ns"])
    require(len(expected) == 288, "pass coverage")
    pooled = {arm: Counter() for arm in "SO"}
    exposure = {}
    for row in rows(directory, "calls"):
        key = int(row["worker"]), int(row["sweep"])
        suite, api, condition, block, arm = workers[key[0]]
        label, ns = int(row["label"]), int(row["elapsed_ns"])
        require(row["ok"] == row["verified"] == "1" and ns > 0, "unverified or invalid call")
        require(int(row["ordinal"]) == len(labels[key]), "call order")
        labels[key].append(label)
        actual[key] += ns
        if suite == "counts" and arm in pooled:
            pooled[arm][label] += ns
            require(exposure.setdefault(label, row["exposure"]) == row["exposure"], "label drift")
    require(dict(actual) == expected, "call and pass sums differ")

    roster, totals = {}, {}
    for key, ns in actual.items():
        worker, sweep = key
        suite, api, start, block, arm = workers[worker]
        order = labels[key]
        require(sorted(order) == list(range(SIZES[suite])), "incomplete pass")
        require(roster.setdefault((suite, block), order) == order, "unmatched roster")
        totals[suite, api, start, PASSES[sweep], block, arm] = ns

    # Nearest rank ceil(6 * 0.5) = 3, not the average of the middle pair.
    medians = {
        (suite, api, arm): sorted(ready[suite, api, "cold", b, arm] for b in BLOCKS)[2]
        for suite, api, arm in product(SIZES, APIS, "SO")
    }
    changes = {}
    with localcontext() as ctx:
        ctx.prec = 50
        for cell, arm in product(CELLS, "OR"):
            ratio = Decimal(1)
            for b in BLOCKS:
                ratio *= Decimal(totals[*cell, b, arm]) / totals[*cell, b, "S"]
            changes[cell, arm] = (ratio ** (Decimal(1) / len(BLOCKS)) - 1) * 100
    return medians, changes, pooled, exposure


def influence(pooled):
    stock, compact = (pooled[a] for a in "SO")
    delta = {i: compact[i] - stock[i] for i in stock}
    top = max(delta, key=delta.get)
    net = sum(delta.values())
    require(delta[top] > 0 and net > 0, "unexpected direction")
    return top, delta[top], 100 * Decimal(delta[top]) / net


def summary(data):
    _, _, pooled, exposure = data
    stock, compact = (pooled[a] for a in "SO")
    top, delta, share = influence(pooled)
    require(exposure[top] == "none", "unexpected leading exposure")
    lines = [
        "Derived COUNT influence across eight API, start and pass combinations",
        "Six blocks per combination and 280 statements give 13,440 calls per arm.",
        "S is stock V5. O is the compact reader and image. Times are integer request ns.",
        "",
        "Subset                          S                 O               O − S",
    ]
    for name, x, y in (
        ("All 280", stock.total(), compact.total()),
        (f"Local label {top}", stock[top], compact[top]),
        ("Other 279", stock.total() - stock[top], compact.total() - compact[top]),
    ):
        lines.append(f"{name:<17} {x:>17,} {y:>17,} {y-x:>19,}")
    lines.extend([
        "",
        f"Label {top} has the largest positive delta, {delta} ns across 48 calls",
        f"per arm. It accounts for {share:.3f}% of the net increase.",
        f"The recorded exposure '{exposure[top]}' means no written direct predicate–object pattern.",
        "This pooled decomposition combines different API clocks for influence analysis.",
        "The chart instead gives each of six paired block ratios equal weight per cell.",
        "",
        "Replay from the results directory with Python 3.12 or 3.14",
        "python3.12 -IBS -Werror overview.py --check",
        "python3.12 -IBS -Werror overview.py > regenerated.svg",
        "python3.12 -IBS -Werror overview.py --summary > regenerated.txt",
        "cmp overview.svg regenerated.svg && cmp summary.txt regenerated.txt",
    ])
    return "\n".join(lines) + "\n"


INK, MUTED = "#142F45", "#465F71"
RULE, GRID = "#BBCBD5", "#DCE6EB"
STOCK, FAST, SLOW = "#7B8998", "#006E82", "#B34A12"


class Figure:
    """Fixed positions and inline attributes keep the chart portable across SVG viewers."""

    def __init__(self, caption):
        self.items = [
            '<svg xmlns="http://www.w3.org/2000/svg" width="1280" height="1260" '
            'viewBox="0 0 1280 1260" role="img" aria-labelledby="title desc">',
            '<title id="title">TripleLight on WDBench. Compact snapshots opened sooner.</title>',
            f'<desc id="desc">{escape(caption)}</desc>',
            '<rect width="1280" height="1260" fill="white"/>',
            '<g font-family="Arial, Helvetica, DejaVu Sans, sans-serif" '
            'style="font-variant-numeric:tabular-nums">',
        ]

    def text(self, x, y, label, size=18, color=INK, bold=False, anchor="start"):
        weight = 700 if bold else 400
        self.items.append(
            f'<text x="{x}" y="{y}" text-anchor="{anchor}" fill="{color}" '
            f'font-size="{size}" font-weight="{weight}">{escape(label)}</text>'
        )

    def line(self, x1, y1, x2, y2, color=GRID, width=1):
        self.items.append(
            f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" '
            f'stroke="{color}" stroke-width="{width}"/>'
        )

    def bar(self, x, y, width, height, color):
        self.items.append(
            f'<rect x="{x:.2f}" y="{y}" width="{width:.2f}" height="{height}" fill="{color}"/>'
        )

    def legend(self, x, y, label, color):
        self.bar(x, y - 13, 15, 15, color)
        self.text(x + 23, y, label, 18, INK, True)

    def cohort(self, suite, y):
        n = SIZES[suite]
        qualifier, kind = ("original", "SELECTs") if suite == "mini" else ("derived", "COUNTs")
        self.text(44, y - 6, f"{n} {qualifier}", 20, INK, True)
        self.text(44, y + 19, kind, 20, INK, True)

    def render(self):
        return "\n".join([*self.items, "</g>", "</svg>", ""])


def readiness(fig, medians):
    fig.text(44, 185, "Cold readiness", 26, bold=True)
    fig.text(278, 184, "Seconds to ready, nearest-rank p50 of six starts", 18, MUTED)
    fig.legend(831, 184, "Stock S", STOCK)
    fig.legend(1013, 184, "Compact O", FAST)
    fig.text(44, 226, "Workload", 17, MUTED, True)
    fig.text(236, 226, "API", 17, MUTED, True)
    fig.text(1236, 226, "Time saved", 17, MUTED, True, "end")
    for tick in range(5):
        x = 418 + tick * 124
        fig.text(x, 226, f"{tick / 2:g}", 17, MUTED, anchor="middle")
        fig.line(x, 237, x, 433, GRID if tick else RULE)
    fig.line(44, 335, 1236, 335)
    for i, (suite, api) in enumerate(product(SIZES, APIS)):
        center = 260 + i * 50
        if i % 2 == 0:
            fig.cohort(suite, center + 25)
        fig.text(236, center + 6, APIS[api], 19)
        for arm, row, color in (("S", center - 10, STOCK), ("O", center + 10, FAST)):
            seconds = Decimal(medians[suite, api, arm]) / 10**9
            width = seconds * 248
            fig.bar(418, row - 7, width, 14, color)
            fig.text(428 + round(width), row + 6, f"{seconds:.3f}", 17, INK, True)
        gain = medians[suite, api, "S"] - medians[suite, api, "O"]
        percent = Decimal(gain) * 100 / medians[suite, api, "S"]
        fig.text(1236, center + 7, f"{percent:.1f}%", 22, FAST, True, "end")


def requests(fig, changes):
    fig.line(44, 455, 1236, 455, RULE, 2)
    fig.text(44, 497, "Request time relative to stock", 26, bold=True)
    fig.legend(831, 496, "Less time", FAST)
    fig.legend(1013, 496, "More time", SLOW)
    fig.text(44, 526, "Percentage change from the geometric mean of six paired block time ratios.", 18, MUTED)
    for x, label in ((44, "Workload"), (236, "API"), (367, "Start"), (466, "Pass")):
        fig.text(x, 582, label, 17, MUTED, True)
    charts = (("O", 610, 876, "Compact O / S"), ("R", 963, 1236, "Reuse R / S"))
    # Use the same −3 to +12 percentage point domain and 16 px per point on both sides.
    for _, origin, _, heading in charts:
        fig.text(origin + 72, 557, heading, 19, INK, True, "middle")
        for tick in (-3, 0, 3, 6, 9, 12):
            x = origin + 16 * tick
            label = f"{tick:+d}".replace("-", "−") if tick else "0"
            fig.text(x, 582, label, 16, MUTED, anchor="middle")
            fig.line(x, 592, x, 1112, GRID if tick else MUTED, 1 if tick else 1.5)
    fig.line(44, 592, 1236, 592, RULE)
    fig.line(896, 540, 896, 1112, GRID)
    for i, cell in enumerate(CELLS):
        suite, api, start, sweep = cell
        y = 608 + 31 * i + 7 * (i // 4)
        if i and i % 2 == 0:
            level = 0 if i % 8 == 0 else 1 if i % 4 == 0 else 2
            line = y - (19 if level < 2 else 16)
            fig.line((44, 236, 367)[level], line, 1236, line, GRID if level else RULE, 1 if level else 2)
        if i % 8 == 0:
            fig.cohort(suite, y + 112)
        if i % 4 == 0:
            fig.text(236, y + 53, APIS[api], 19)
        if i % 2 == 0:
            fig.text(367, y + 22, start.capitalize(), 18)
        fig.text(466, y + 6, sweep.capitalize(), 18, MUTED)
        for arm, origin, right, _ in charts:
            value = changes[cell, arm]
            require(-3 <= value <= 12, "data outside fixed domain")
            color = FAST if value < 0 else SLOW
            length = value * 16
            fig.bar(origin + min(0, length), y - 8, abs(length), 16, color)
            label = f"{value:+.2f}%".replace("-", "−")
            fig.text(right, y + 6, label, 17, color, True, "end")


def chart(data):
    medians, changes, pooled, _ = data
    losses = sum(v > 0 for v in changes.values())
    line = f"Total request time rose in {losses} of {len(changes)} comparisons against stock V5."
    fig = Figure(
        "Four cold-start comparisons show lower median readiness times for compact offsets. "
        + line + " Negative percentages mean faster requests. Each API has its own clock."
    )
    fig.text(44, 42, "TRIPLELIGHT   /   WDBENCH", 18, FAST, True)
    fig.text(1236, 42, "1,253,567,798 triples   ·   Optimizer statistics off", 18, MUTED, anchor="end")
    fig.text(44, 94, "Compact snapshots opened sooner", 42, INK, True)
    fig.text(44, 130, line, 22, MUTED)
    readiness(fig, medians)
    requests(fig, changes)
    fig.line(44, 1112, 1236, 1112, RULE, 2)
    _, _, share = influence(pooled)
    fig.text(44, 1144, f"One statement accounted for {share:.1f}% of the pooled O − S request time increase on derived COUNTs.", 18, INK, True)
    fig.text(44, 1175, "S uses stock V5. O changes the reader and frame directory. R also requests range reuse.", 18, MUTED)
    fig.text(44, 1204, "Cold and reopen describe process starts. Each fresh pass runs first, then the same process repeats it.", 18, MUTED)
    fig.text(44, 1233, "Rust traverses owned results. HTTP includes a new loopback connection and the full response body.", 18, MUTED)
    return fig.render()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--acquisition", type=Path, default=HERE / "acquisition")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--summary", action="store_true", help="write the pooled influence summary")
    mode.add_argument("--check", action="store_true", help="verify both generated files byte for byte")
    args = parser.parse_args()
    data = reduce(args.acquisition)
    outputs = {"overview.svg": chart(data).encode(), "summary.txt": summary(data).encode()}
    if args.check:
        for name, payload in outputs.items():
            require((HERE / name).read_bytes() == payload, f"changed {name}")
        print("Verified overview.svg and summary.txt from all 45,504 calls.")
    else:
        sys.stdout.buffer.write(outputs["summary.txt" if args.summary else "overview.svg"])


if __name__ == "__main__":
    main()
