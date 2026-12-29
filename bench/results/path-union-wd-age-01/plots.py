"""Static self-contained charts. A point is a worker in one pass, never an API-pooled mean."""

from html import escape
from math import floor, ceil
from checks import ARMS, BUDGETS, LABELS, need

INK = "#142f43"
SLATE = "#475f70"
TEAL = "#006957"
BLUE = "#205993"
RUST = "#913f25"
LINE = "#dae5eb"
MIST = "#f4f8fa"


class Plot:
    def __init__(self, width, height, title, desc):
        self.lines = [
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" role="img" aria-labelledby="title description">',
            '<title id="title">' + escape(title) + "</title>",
            '<desc id="description">' + escape(desc) + "</desc>",
            '<rect width="100%" height="100%" fill="#fff"/>',
            '<g font-family="Arial, Helvetica, sans-serif" style="font-variant-numeric:tabular-nums">',
        ]

    def text(self, x, y, label, size=15, color=INK, bold=400, anchor="start"):
        self.lines.append(
            f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" font-weight="{bold}" text-anchor="{anchor}">{escape(str(label))}</text>'
        )

    def rect(self, x, y, w, h, color, r=0):
        self.lines.append(
            f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="{color}"/>'
        )

    def line(self, x, y, u, v, color=LINE, stroke=1):
        self.lines.append(
            f'<line x1="{x:.2f}" y1="{y}" x2="{u:.2f}" y2="{v}" stroke="{color}" stroke-width="{stroke}"/>'
        )

    def dot(self, x, y, color):
        self.lines.append(
            f'<circle cx="{x:.2f}" cy="{y}" r="3" fill="{color}" fill-opacity="0.74"/>'
        )

    def finish(self):
        return ("\n".join(self.lines + ["</g>", "</svg>"]) + "\n").encode("utf-8")


def latency(summary, api):
    label = "Embedded Rust" if api == "rust" else "Loopback HTTP"
    title = label + "   /   Native request times"
    p = Plot(
        1200,
        764,
        title,
        "First and repeat calls in eight paired blocks at one GiB. "
        "Neither off arm returned answers. Bars show percentage change in elapsed time from Paged to Age minima.",
    )
    p.text(
        36,
        37,
        "WDBENCH    /    POSITIVE RETURN    /    1 GiB QUERY ALLOWANCE",
        14,
        TEAL,
        700,
    )
    p.text(36, 81, title, 33, INK, 700)
    boundary = (
        "Embedded ID execution excludes typed export."
        if api == "rust"
        else "Connection and response drain are included."
    )
    p.text(
        36,
        112,
        boundary
        + "  One process per pair of calls. The panels have different time scales.",
        17,
        SLATE,
    )
    by = {(c["arm"], c["sample"]): c for c in summary["cells"] if c["api"] == api}
    p.text(38, 158, "Strategy", 17, INK, 700)
    for i, arm in enumerate(ARMS):
        y = 223 + i * 48
        p.rect(
            26,
            y - 21,
            1148,
            43,
            "#e4f4ee" if arm == "age_minima" else MIST if i % 2 == 0 else "#ffffff",
            5,
        )
        p.text(38, y + 6, LABELS[arm], 18, TEAL if arm == "age_minima" else INK, 700)
    p.line(36, 390, 1160, 390)
    p.text(
        36,
        418,
        "Each dot is a verified answer. Vertical ticks mark p50. With eight observations, nearest-rank p95 and p99 both equal the maximum.",
        16,
        SLATE,
    )
    p.text(36, 469, "Age minima time relative to Paged", 24, INK, 700)
    p.text(
        1160, 469, "Below zero is faster. Above zero is slower.", 17, SLATE, 400, "end"
    )
    for x, part, name, tick in [
        (177, "first", "First request", 100),
        (686, "repeat", "Repeat request", 30),
    ]:
        width = 281
        p.text(x, 158, name + "  ·  ms", 17, INK, 700)
        for dx, caption in ((387, "p50"), (466, "max")):
            p.text(x + dx, 158, caption, 16, SLATE, 700, "end")
        values = [
            v / 1e6
            for (a, t), m in by.items()
            if t == part
            for v in m.get("native_ns", {}).get("blocks", [])
        ]
        low = floor(min(values) / tick) * tick
        high = ceil(max(values) / tick) * tick

        def pos(ms):
            return x + (ms - low) * width / (high - low)

        for t in range(low, high + 1, tick):
            u = round(pos(t), 2)
            p.line(u, 197, u, 387)
            p.text(u, 186, t, 14, SLATE, 400, "middle")
        for i, arm in enumerate(ARMS):
            y = 223 + 48 * i
            cell = by[arm, part]
            d = cell.get("native_ns")
            if not d:
                p.rect(x + 21, y - 15, 252, 30, "#ffefe6", 6)
                p.text(
                    x + 147,
                    y + 5,
                    f"{cell['assigned']} memory refusals",
                    16,
                    RUST,
                    700,
                    "middle",
                )
                for dx in (387, 466):
                    p.text(x + dx, y + 6, "—", 17, RUST, 700, "end")
                continue
            color = TEAL if arm == "age_minima" else BLUE
            p.line(pos(d["minimum"] / 1e6), y, pos(d["maximum"] / 1e6), y, "#9bafbc", 2)
            for k, v in enumerate(d["blocks"]):
                p.dot(pos(v / 1e6), y + (k * 3 % 5 - 2) * 4, color)
            m = pos(d["p50"] / 1e6)
            p.line(m, y - 13, m, y + 13, INK, 3)
            for dx, k in ((387, "p50"), (466, "maximum")):
                p.text(x + dx, y + 6, f"{d[k] / 1e6:.1f}", 17, color, 700, "end")
        r = next(
            r
            for r in summary["pairs"]
            if (r["api"], r["sample"], r["field"], r["arm"], r["denominator"])
            == (api, part, "native_ns", "age_minima", "paged")
        )
        left = x - 42
        p.text(left, 511, name, 17, INK, 700)
        p.text(left + 447, 511, f"{r['slower']} / 8 slower", 16, RUST, 700, "end")
        for pct in (-20, 0, 20):
            y = 606 - pct * 3.6
            p.line(left, y, left + 448, y, SLATE if pct == 0 else LINE)
            p.text(
                left - 12, y + 5, (f"{pct:+d}%" if pct else "0"), 14, SLATE, 400, "end"
            )
        for i, ratio in enumerate(r["block_ratios"]):
            delta = (ratio - 1) * 100
            need(abs(delta) <= 20, "ratio scale")
            h = round(abs(delta) * 3.6, 2)
            u = left + i * 56 + 8
            p.rect(
                u,
                round(606 - h, 2) if delta > 0 else 606,
                40,
                h,
                RUST if delta > 0 else TEAL,
                1,
            )
            p.text(
                u + 20,
                596 - h if delta > 0 else 624 + h,
                f"{delta:+.1f}%",
                12,
                RUST if delta > 0 else TEAL,
                700,
                "middle",
            )
            p.text(u + 20, 700, i + 1, 13, SLATE, 400, "middle")
        p.text(
            left,
            737,
            f"Paired geometric mean   {r['geometric_ratio']:.4f}×",
            16,
            INK,
            700,
        )
        p.text(
            left + 448, 737, f"Worst block   {r['worst_block']}", 15, SLATE, 400, "end"
        )
    return p.finish()


def budget(summary):
    by = {}
    for point in summary["physical"]:
        key = (point["arm"], point["budget_mib"])
        for field in ("edge_seeks", "component_peak"):
            value = point[field]
            need(by.setdefault((*key, field), value) == value, "profile variation")
    for b in BUDGETS:
        need(
            by["paged", b, "component_peak"] == by["age_minima", b, "component_peak"],
            "component variation",
        )
    before = by["paged", 1, "edge_seeks"]
    after = by["age_minima", 1, "edge_seeks"]
    title = f"{before - after:,} fewer edge seeks, unchanged workspace"
    p = Plot(
        1130,
        636,
        title,
        "The charged component peaks matched in all traced pairs. Median elapsed times and individual block ratios can disagree. Intervals show sensitivity to dropping one block at a time.",
    )
    p.text(
        38,
        35,
        "WDBENCH    /    POSITIVE RETURN    /    ONE SELECTED TARGET",
        14,
        TEAL,
        700,
    )
    p.text(38, 78, title, 33, INK, 700)
    p.text(
        38,
        113,
        "Every enabled target trace had 235 correct terms and at most 75 unresolved vertices.",
        17,
        SLATE,
    )
    p.rect(24, 133, 1080, 147, MIST, 7)
    p.text(40, 165, "Traced calls", 17, SLATE, 700)
    for i, arm in enumerate(ARMS[:2]):
        y = 210 + i * 43
        p.text(42, y, LABELS[arm], 20, TEAL if i else BLUE, 700)
        p.text(412, y, f"{by[arm, 1, 'edge_seeks']:,}", 21, INK, 700, "end")
        for b, x in ((1, 735), (1024, 1070)):
            p.text(x, y, f"{by[arm, b, 'component_peak']:,} B", 21, INK, 700, "end")
    for x, label in (
        (412, "Edge seeks"),
        (735, "Peak at 1 MiB"),
        (1070, "Peak at 1 GiB"),
    ):
        p.text(x, 165, label, 17, SLATE, 700, "end")
    p.line(40, 178, 1080, 178)
    p.text(38, 320, "Time change at 1 GiB", 23, INK, 700)
    p.text(
        1080,
        320,
        "Age minima relative to Paged, using untraced native times",
        17,
        SLATE,
        400,
        "end",
    )

    def xpos(value):
        return 430 + (value - 1) * 9400

    for t in (-1, 0, 1, 2, 3, 4, 5):
        x = xpos(1 + t / 100)
        p.line(x, 369, x, 537, SLATE if t == 0 else LINE)
        p.text(x, 359, "0" if t == 0 else f"{t:+d}%", 15, SLATE, 400, "middle")
    p.text(1080, 358, "Change", 16, SLATE, 700, "end")
    for i, r in enumerate(v for v in summary["pairs"] if v["field"] == "native_ns"):
        y = 393 + i * 42
        label = (
            ("Embedded Rust" if r["api"] == "rust" else "Loopback HTTP")
            + " · "
            + r["sample"]
        )
        p.text(38, y + 5, label, 17, INK, 600)
        low, high = r["omit_min"], r["omit_max"]
        need(0.99 <= low < high <= 1.05, "sensitivity scale")
        p.line(xpos(low), y, xpos(high), y, SLATE, 3)
        for z in (low, high):
            p.line(xpos(z), y - 6, xpos(z), y + 6, SLATE, 2)
        value = r["geometric_ratio"]
        color = RUST if value > 1 else TEAL
        p.rect(round(xpos(value) - 7, 2), y - 7, 14, 14, color, 7)
        p.text(1080, y + 6, f"{value - 1:+.2%}", 18, color, 700, "end")
    p.text(
        38,
        573,
        "Dots show the geometric mean across eight matched blocks. Positive means slower.",
        17,
        INK,
        700,
    )
    p.text(
        38,
        602,
        "Lines show the range after omitting one block at a time. This describes sensitivity to specific observations.",
        16,
        SLATE,
    )
    return p.finish()


def charts(summary):
    return {
        "budget.svg": budget(summary),
        **{api + ".svg": latency(summary, api) for api in ("rust", "http")},
    }
