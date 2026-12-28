"""Deterministic SVG for the WDBench M/N/S full sweeps, Python 3.12 standard library."""
import json
import sys
from html import escape
from pathlib import Path
from typing import NamedTuple


NS = 1_000_000_000
ARMS = "MNS"
MODES = ("ids", "http")
LABEL = {"ids": "Rust IDs", "http": "HTTP"}
CLOCK = {"ids": "Parse through result visits", "http": "Request through the capped response read"}
INK, MUTED, RULE = "#142b3c", "#435c6d", "#c5d2d8"
BLUE, PALE = "#195a7b", "#badce9"
TEAL, MINT = "#006957", "#a8d7ca"
RUST, PEACH = "#9d3f13", "#f2c3a5"
GOLD, GRAY = "#c68b1e", "#d1dbe1"
WHITE = "#ffffff"


def require(ok):
    if not ok:
        raise ValueError("Inconsistent full-sweep aggregates")


def integer(n, maximum=2658):
    require(type(n) is int and 0 <= n <= maximum)
    return n


def ns(n):
    return integer(n, 86_400 * NS)


def fixed(a, b, places):
    # Integer half-up formatting, independent of decimal context and locale.
    scale = 10 ** places
    rounded = (2 * a * scale + b) // (2 * b)
    if not places:
        return f"{rounded:,}"
    whole, fraction = divmod(rounded, scale)
    return f"{whole:,}.{fraction:0{places}d}"


def seconds(t):
    return fixed(t, NS, 2)


class Times(NamedTuple):
    count: int
    start: int
    end: int

    @property
    def saving(self):
        return self.start - self.end


def times(block):
    common = block["common"]
    a, b = (common[k] for k in ("a", "b"))
    n = integer(a["n"])
    x, y = ns(a["sum"]), ns(b["sum"])
    require(n == integer(b["n"]) and 0 < n <= integer(block["assigned"]) and x and y)
    require(tuple(common["sum_ratio_a_b"]) == (x, y))
    return Times(n, x, y)


class Sweep(NamedTuple):
    matched: int
    driver: int
    clocks: int
    memory: int
    rows: int
    size: int
    timeouts: int
    restarts: int


def sweep(entry, matched, total):
    status = entry["by_status"]
    counts = [integer(status[k]["n"]) for k in
              ("memory_limit", "oversized_rows", "oversized_bytes", "timeout")]
    require(integer(entry["attempts"]) == 2658 and integer(entry["all_wall_ns"]["n"]) == 2658)
    require(integer(status["ok"]["n"]) == total + 16)
    require(integer(status["unsupported_bnode"]["n"]) == 3 and sum(counts) == 1403)
    require(sum(integer(v["n"]) for v in status.values()) == 2658)
    clocks = integer(entry["available_native_ns"]["n"])
    require(clocks + integer(entry["refused_native_missing"]) == 2658)
    numerator, driver = entry["verified_per_s"]
    require(ns(numerator) == total * NS and ns(driver) >= matched)
    return Sweep(matched, driver, clocks, *counts, integer(entry["restarts"]))


class Mode(NamedTuple):
    full: Times
    four: Times
    rest: Times
    faster: int
    slower: int
    fast_tail: int
    slow_tail: int
    sweeps: tuple


def read_mode(report, mode):
    rows = report["modes"][mode]
    for name, pair in (("primary", "MS"), ("source_drift", "MN"), ("same_trial", "NS")):
        item = rows[name]
        require((item["A"], item["B"]) == tuple(pair))
        require(item["panels"]["all"]["assigned"] == 2658)
    trial = rows["same_trial"]
    panels = trial["panels"]
    full, four, rest = [times(panels[k]) for k in ("all", "largest_four", "without_four")]
    require((full.count, four.count, rest.count) == (1236, 4, 1232))
    require(panels["largest_four"]["assigned"] == 4 and panels["without_four"]["assigned"] == 2654)
    require(four.start + rest.start == full.start and four.end + rest.end == full.end)
    require(full.saving > four.saving > 0 and times(panels["six"]) == full)
    require(fixed(four.saving * 100, full.saving, 0) == "89")
    drift = times(rows["source_drift"]["panels"]["all"])
    primary = times(rows["primary"]["panels"]["all"])
    require(primary == Times(full.count, drift.start, full.end))
    require(drift == Times(full.count, primary.start, full.start))
    sensitivity = trial["sensitivity"]["all"]
    faster, slower = [integer(sensitivity[k]) for k in ("faster", "slower")]
    require(faster < slower and faster + slower == full.count and sensitivity["ties"] == 0)
    # Use tail cardinalities only. Never put any case identifier in the image.
    tails = [len(panels["all"][k]) for k in ("improvements", "regressions")]
    require(tails[0] <= faster and tails[1] <= slower)
    service = report["service"]
    sweeps = tuple(sweep(service[f"full-{arm}-{mode}"], duration, full.count)
                   for arm, duration in zip(ARMS, (primary.start, full.start, full.end)))
    return Mode(full, four, rest, faster, slower, *tails, sweeps)


def read_report(report):
    agreements = report["agreements"]["full"]
    require(len(agreements) == 15)
    for pair in agreements.values():
        for population, assigned, complete in (("referenced", 1249, 1236), ("unreferenced", 1409, 16)):
            a = pair[population]
            require(a["assigned"] == assigned and a["complete"] == a["typed_equal"] == complete)
    return {m: read_mode(report, m) for m in MODES}


class Drawing:
    def __init__(self, title):
        self.parts = [
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1600 1216" '
            'width="1600" height="1216" role="img" aria-labelledby="title desc">',
            f'<title id="title">{escape(title)}</title>',
            '<desc id="desc">Six WDBench sweeps compare three configurations on two interfaces. '
            'Four of 1,236 verified queries account for most net time saved. More queries slowed down '
            'than sped up on both interfaces. The table includes all 2,658 requests per sweep.</desc>',
            '<style>text{font-family:Arial,Helvetica,"Liberation Sans",sans-serif;'
            'font-variant-numeric:tabular-nums}.headline{font-family:Georgia,"DejaVu Serif",serif}</style>',
        ]
        self.rect(0, 0, 1600, 1216, WHITE)

    def rect(self, x, y, w, h, color):
        self.parts.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{color}"/>')

    def text(self, x, y, value, size=21, color=INK, bold=False, anchor="start", attr=""):
        weight = 700 if bold else 400
        self.parts.append(f'<text x="{x}" y="{y}" fill="{color}" font-size="{size}" '
                          f'font-weight="{weight}" text-anchor="{anchor}"{attr}>{escape(str(value))}</text>')

    def number(self, x, y, value, size=21, color=INK, bold=False):
        self.text(x, y, value, size, color, bold, "end")

    def finish(self):
        return ("\n".join(self.parts + ["</svg>", ""])).encode("utf-8")


def width(a, b, span):
    return (2 * a * span + b) // (2 * b)

def heading(d, data, title):
    d.text(64, 47, "WDBENCH   /   SATURATED CRJ", 19, BLUE, True, attr=' letter-spacing="2"')
    d.number(1536, 47, "6 FULL SWEEPS     ·     15,948 REQUESTS", 18, MUTED, True)
    d.text(61, 112, title, 51, INK, True, attr=' class="headline"')
    drop = [fixed(data[m].full.saving * 100, data[m].full.start, 1) for m in MODES]
    d.text(64, 157, f"With saturated CRJ enabled, the same 1,236 verified queries took {drop[0]}% less time via Rust IDs "
                    f"and {drop[1]}% less via HTTP.", 24, MUTED)
    x = 64
    for count, color in ((1236, BLUE), (16, GOLD), (1406, GRAY)):
        w = width(count, 2658, 1472)
        d.rect(x, 185, w, 12, color)
        x += w
    d.text(64, 233, "2,658 queries per sweep", 22, INK, True)
    for x, color, label in [(421, BLUE, "1,236 verified (46.5%)"),
                            (763, GOLD, "16 complete without V3 coverage"),
                            (1279, GRAY, "1,406 incomplete")]:
        d.rect(x, 216, 17, 17, color)
        d.text(x + 28, 232, label, 21, INK, True)


def compare(d, x, mode, group):
    full, four, rest = group.full, group.four, group.rest
    w = 690
    right = x + w
    d.text(x, 294, LABEL[mode], 34, INK, True)
    d.number(right, 294, f"{seconds(full.saving)} s saved", 30, BLUE, True)
    d.text(x, 326, CLOCK[mode], 20, MUTED)
    pct = fixed(four.saving * 100, full.saving, 1)
    d.number(right, 326, f"{pct}% from four queries", 20, BLUE, True)
    split = width(four.saving, full.saving, w)
    d.rect(x, 347, split, 49, BLUE)
    d.rect(x + split, 347, w - split, 49, PALE)
    d.text(x + split // 2, 379, f"{seconds(four.saving)} s", 22, WHITE, True, "middle")
    d.text(x + split + (w - split) // 2, 378, f"{seconds(rest.saving)} s", 18, INK, True, "middle")
    d.text(x, 433, "Verified queries", 19, MUTED, True)
    for col, label in [(355, "N  ·  Off"), (542, "S  ·  On"), (690, "N / S")]:
        d.number(x + col, 433, label, 19, MUTED, True)
    d.rect(x, 445, w, 1, RULE)
    for y, label, block, marker in [(478, "Four queries", four, BLUE),
                                    (519, "Other 1,232", rest, PALE),
                                    (563, "All 1,236", full, None)]:
        total = marker is None
        if marker:
            d.rect(x, y - 16, 16, 16, marker)
        else:
            d.rect(x, y - 31, w, 1, RULE)
        d.text(x + (0 if total else 27), y, label, 22, INK, total)
        d.number(x + 355, y, f"{seconds(block.start)} s", 22, INK, total)
        d.number(x + 542, y, f"{seconds(block.end)} s", 22, INK, total)
        d.number(right, y, fixed(block.start, block.end, 3) + "×", 23, BLUE, True)
    d.text(x, 613, f"{group.faster:,} faster with S", 22, TEAL, True)
    d.number(right, 613, f"{group.slower:,} slower with S", 22, RUST, True)
    pivot = width(group.faster, full.count, w)
    fast, slow = [width(v, full.count, w) for v in (group.fast_tail, group.slow_tail)]
    d.rect(x, 630, pivot, 28, MINT)
    d.rect(x + pivot, 630, w - pivot, 28, PEACH)
    d.rect(x + pivot - 1, 630, 2, 28, WHITE)
    d.rect(x, 630, fast, 28, TEAL)
    d.rect(right - slow, 630, slow, 28, RUST)
    d.text(x, 689, f"{group.fast_tail} with N/S > 1.5×", 20, TEAL, True)
    d.number(right, 689, f"{group.slow_tail} with S/N > 1.5×", 20, RUST, True)


def table(d, data):
    d.rect(64, 722, 1472, 2, INK)
    d.text(64, 770, "Full sweeps", 30, INK, True)
    d.number(1536, 769, "M  Prior main (#752)     ·     N  Candidate with CRJ off     ·     S  Same build with saturated CRJ on",
             21, INK, True)
    columns = [(418, "Matched (s)"), (568, "Driver (s)"), (713, "Verified/s"),
               (833, "Timed"), (983, "Memory cap"), (1118, "Row cap"), (1251, "Byte cap"),
               (1397, "Timeouts"), (1527, "Restarts")]
    d.rect(64, 791, 1472, 43, "#eaf0f3")
    d.text(76, 819, "Interface", 19, MUTED, True)
    d.text(218, 819, "Arm", 19, MUTED, True)
    for x, label in columns:
        d.number(x, 819, label, 19, MUTED, True)
    for j, mode in enumerate(MODES):
        base = 865 + j * 125
        if j:
            d.rect(64, base - 36, 1472, 1, RULE)
        d.text(76, base, LABEL[mode], 22, INK, True)
        for i, (arm, row) in enumerate(zip(ARMS, data[mode].sweeps)):
            y = base + i * 38
            if arm == "S":
                d.rect(198, y - 27, 1338, 36, "#eff6f9")
            d.text(238, y, arm, 21, BLUE if arm == "S" else INK, True, "middle")
            rate = fixed(data[mode].full.count * NS, row.driver, 4)
            values = [seconds(row.matched), seconds(row.driver), rate] + [f"{v:,}" for v in row[2:]]
            for j_col, ((x, _), v) in enumerate(zip(columns, values)):
                d.number(x, y, v, 21, INK, j_col < 3 and arm == "S")
    d.rect(64, 1087, 1472, 1, RULE)
    for y, sentence in [
        (1118, "Matched time sums the same 1,236 verified queries in all six sweeps. N/S above 1 favors S. Dark ends mark ratios above 1.5×."),
        (1145, "Verified/s uses full driver time. “Timed” counts native clocks. Wall clocks cover every request. Three blank-node cases failed per sweep."),
        (1172, "Each configuration ran once per interface with one client and four threads. Matched time excludes timeouts. Cap columns count refusals."),
    ]:
        d.text(64, y, sentence, 18, MUTED)


def svg(report) -> bytes:
    data = read_report(report)
    title = "Four queries accounted for 89% of net time saved"
    d = Drawing(title)
    heading(d, data, title)
    d.rect(799, 267, 2, 429, RULE)
    for mode, x in zip(MODES, (64, 846)):
        compare(d, x, mode, data[mode])
    table(d, data)
    return d.finish()


if __name__ == "__main__":
    if len(sys.argv) > 3:
        raise SystemExit("figure.py [report.json [figure.svg]]")
    source = Path(sys.argv[1]).read_bytes() if len(sys.argv) >= 2 else sys.stdin.buffer.read()
    output = svg(json.loads(source))
    if len(sys.argv) == 3:
        Path(sys.argv[2]).write_bytes(output)
    else:
        sys.stdout.buffer.write(output)
