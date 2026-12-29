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
        "Neither off arm returned answers. Bars show percentage change in elapsed time from Lowlink to Gabow.",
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
            "#e4f4ee" if arm == "gabow" else MIST if i % 2 == 0 else "#ffffff",
            5,
        )
        p.text(38, y + 6, LABELS[arm], 18, TEAL if arm == "gabow" else INK, 700)
    p.line(36, 390, 1160, 390)
    p.text(
        36,
        418,
        "Each dot is a verified answer. Vertical ticks mark p50. With eight observations, nearest-rank p95 and p99 both equal the maximum.",
        16,
        SLATE,
    )
    p.text(36, 469, "Gabow time relative to Lowlink", 24, INK, 700)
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
            color = TEAL if arm == "gabow" else BLUE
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
            == (api, part, "native_ns", "gabow", "lowlink")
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
    data = {}
    for point in summary["physical"]:
        if point["phase"] == "diagnostic":
            key = point["budget_mib"], point["arm"]
            row = (
                point["id_bytes"],
                point["sparse"]["fixed_bytes"],
                point["stack_bytes"],
                point["component_peak"],
            )
            need(
                data.setdefault(key, row) == row and sum(row[:3]) == row[3],
                "shared diagnostic charge",
            )
    for arm in ARMS[:2]:
        need(
            all(data[b, arm] == data[1024, arm] for b in BUDGETS[1:]),
            "high-budget grouping",
        )
    title = "Gabow paid for one page of active slots"
    p = Plot(
        1120,
        636,
        title,
        "Two paired diagnostic comparisons, with identical charges on embedded Rust and HTTP. Both enabled builds answered in one MiB. The larger query budgets had the same workspace per strategy.",
    )
    p.text(
        34, 36, "WDBENCH    /    POSITIVE RETURN    /    COMPONENT PEAK", 14, TEAL, 700
    )
    p.text(34, 80, title, 32, INK, 700)
    p.text(
        34,
        112,
        "Both searches held at most 75 vertices across 179,616 candidates. Gabow allocated one 512-entry page.",
        17,
        SLATE,
    )
    colors = ["#49739d", "#b87b2b", TEAL]
    for i, (dx, label) in enumerate(
        [
            (36, "Retained IDs"),
            (228, "Fixed search state"),
            (478, "Stack reservation and metadata"),
        ]
    ):
        p.rect(dx, 143, 17, 17, colors[i], 3)
        p.text(dx + 25, 157, label, 16, INK, 600)
    p.text(1080, 157, "Peak bytes", 16, SLATE, 700, "end")

    def at(value):
        return round(180 + value / 1_400_000 * 733, 2)

    for tick in range(0, 1_400_001, 350000):
        x = at(tick)
        p.line(x, 214, x, 516)
        p.text(x, 204, f"{tick:,}", 14, SLATE, 400, "middle")
    for i, (b, label) in enumerate(((1, "1 MiB"), (1024, "2, 4 and 1,024 MiB"))):
        y = 237 + i * 154
        p.text(36, y, label + (" allowances" if i else " allowance"), 16, INK, 700)
        for j, arm in enumerate(ARMS[:2]):
            v = y + j * 46 + 16
            p.text(36, v + 22, LABELS[arm], 18, TEAL if j else BLUE, 700)
            row = data[b, arm]
            prev = 0
            for color, value in zip(colors, row[:3], strict=True):
                p.rect(at(prev), v, round(at(prev + value) - at(prev), 2), 31, color)
                prev += value
            p.text(1080, v + 23, f"{row[3]:,}", 21, TEAL if j else INK, 700, "end")
    p.rect(24, 534, 1072, 81, MIST, 8)
    p.text(
        38,
        565,
        "Both enabled arms matched in all 12 confirmation launches per interface at 1 MiB.",
        19,
        INK,
        700,
    )
    p.text(
        38,
        594,
        "The bars include overlapping operator charges only. Process peak RSS and cgroup peaks are measured separately.",
        16,
        SLATE,
    )
    return p.finish()


def charts(summary):
    return {
        "budget.svg": budget(summary),
        **{api + ".svg": latency(summary, api) for api in ("rust", "http")},
    }
