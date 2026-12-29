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
        "First and repeat calls in 16 paired blocks at one GiB. "
        "Off returned no answers. Bars show percentage change in elapsed time from Dense to Sparse.",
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
            "#e4f4ee" if arm == "sparse" else MIST if i % 2 == 0 else "#ffffff",
            5,
        )
        p.text(38, y + 6, LABELS[arm], 18, TEAL if arm == "sparse" else INK, 700)
    p.line(36, 390, 1160, 390)
    p.text(
        36,
        418,
        "Each dot is a verified answer. Vertical ticks mark p50. With 16 observations, nearest-rank p95 and p99 both equal the maximum.",
        16,
        SLATE,
    )
    p.text(36, 469, "Sparse time relative to Dense", 24, INK, 700)
    p.text(
        1160, 469, "Below zero is faster. Above zero is slower.", 17, SLATE, 400, "end"
    )
    for x, part, name, tick in [
        (153, "first", "First request", 100),
        (686, "repeat", "Repeat request", 30),
    ]:
        width = 294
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
            color = TEAL if arm == "sparse" else BLUE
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
            == (api, part, "native_ns", "sparse", "dense")
        )
        left = x - 42
        p.text(left, 511, name, 17, INK, 700)
        p.text(left + 447, 511, f"{r['slower']} / 16 slower", 16, RUST, 700, "end")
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
            u = left + i * 28 + 4
            p.rect(
                u,
                round(606 - h, 2) if delta > 0 else 606,
                20,
                h,
                RUST if delta > 0 else TEAL,
                1,
            )
            p.text(u + 10, 700, i + 1, 13, SLATE, 400, "middle")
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
    p = Plot(
        1150,
        648,
        "At 1 MiB only Sparse finished the target",
        "One diagnostic per interface per setting. Twenty-four more sparse launches confirmed this selected case. "
        "At two MiB Dense used fewer measured bytes. At one GiB Sparse used fewer.",
    )
    p.text(
        34,
        36,
        "WDBENCH    /    POSITIVE RETURN    /    MEMORY ALLOWANCE",
        14,
        TEAL,
        700,
    )
    p.text(34, 79, "At 1 MiB only Sparse finished the target", 32, INK, 700)
    p.text(
        34,
        111,
        "Each cell shows one embedded call and one HTTP call. All successful responses matched the 235-row answer.",
        17,
        SLATE,
    )
    probes = [r for r in summary["target"] if r["phase"] == "diagnostic"]
    p.text(38, 154, "Strategy", 16, INK, 700)
    for j, b in enumerate(BUDGETS):
        p.text(275 + j * 237, 154, f"{b:,} MiB", 16, INK, 700, "middle")
    for i, arm in enumerate(ARMS):
        y = 187 + 43 * i
        p.text(38, y + 6, LABELS[arm], 17, TEAL if arm == "sparse" else INK, 700)
        for j, b in enumerate(BUDGETS):
            records = [r for r in probes if r["arm"] == arm and r["budget_mib"] == b]
            need(
                len(records) == 2 and records[0]["status"] == records[1]["status"],
                "paired diagnostic",
            )
            ok = records[0]["status"] == "match"
            u = 275 + 237 * j
            p.rect(u - 113, y - 18, 226, 36, "#e4f4ee" if ok else "#fcf0ea", 5)
            p.text(
                u,
                y + 6,
                "2 matches" if ok else "2 refusals",
                16,
                TEAL if ok else RUST,
                700,
                "middle",
            )
    p.text(36, 367, "Separate confirmation at 1 MiB", 17, INK, 700)
    p.text(
        338,
        367,
        "Sparse returned the exact answer on 12 / 12 fresh launches per interface.",
        17,
        SLATE,
    )
    p.line(36, 390, 1114, 390)
    p.text(36, 429, "Measured component peaks depend on the reservation", 23, INK, 700)
    for j, b in enumerate((2, 1024)):
        x = 36 + 546 * j
        p.text(x, 465, f"{b:,} MiB allowance", 16, SLATE, 700)
        for i, arm in enumerate(("dense", "sparse")):
            y = 503 + i * 39
            rows = [
                r
                for r in summary["physical"]
                if r["phase"] == "diagnostic"
                and r["arm"] == arm
                and r["budget_mib"] == b
            ]
            peaks = {r["component_peak"] for r in rows}
            need(len(rows) == 2 and len(peaks) == 1, "paired peaks")
            n = peaks.pop()
            p.text(x, y + 6, LABELS[arm], 16, INK, 700)
            p.rect(
                x + 82,
                y - 10,
                round(n * 295 / 4100000, 2),
                20,
                BLUE if i == 0 else TEAL,
                3,
            )
            p.text(x + 502, y + 6, f"{n:,} B", 16, INK, 700, "end")
    p.line(36, 574, 1114, 574)
    p.text(
        36,
        604,
        "Both searches retained the same compressed column. Sparse paid for 65,535 stack slots at both settings shown above.",
        16,
        SLATE,
    )
    p.text(
        36,
        628,
        "At 1 MiB it reserved 41,976 slots and used at most 75. These are operator charges. Process memory is reported separately.",
        16,
        SLATE,
    )
    return p.finish()


def charts(summary):
    return {
        "budget.svg": budget(summary),
        **{api + ".svg": latency(summary, api) for api in ("rust", "http")},
    }
