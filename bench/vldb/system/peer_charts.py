"""Check the published competitor charts, or regenerate them with --write."""

import argparse
import hashlib
import json
import math
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
REPORTS = ROOT / "bench/results"
ASSETS = ROOT / "docs/site/assets"
INPUTS = {
    "embedded-controls-01/receipt.json": "82fed6feeaec82ea21c18409f5ac8c5d6ff2124158f0e7aa919b7ef283325914",
    "system-peers-01/repair/report.json": "046b659316c72d0efde62f8b4b5e2356cde3f06cfe984eec60e1ec92e2a7e149",
    "system-peers-01/semantics.json": "58d973c8ac84801b42ffb30f1135063f35993efd4517104355c372faa0eac953",
}
GENERATED = {
    "triplelight-rust": "TripleLight Rust",
    "triplelight-python": "TripleLight Python",
    "pyoxigraph": "PyOxigraph",
    "duckdb-triples": "DuckDB triples",
    "duckdb-wide": "DuckDB wide",
}
CAPTURED = {"triplelight-python": "TripleLight Python", "pyoxigraph": "PyOxigraph"}
HTTP = {
    "base": "TripleLight base",
    "candidate": "TripleLight candidate",
    "oxigraph": "Oxigraph",
    "fuseki": "Jena Fuseki",
    "qlever": "QLever",
    "virtuoso": "Virtuoso",
}


def read(name):
    raw = (REPORTS / name).read_bytes()
    if hashlib.sha256(raw).hexdigest() != INPUTS[name]:
        raise ValueError(f"Unexpected report digest for {name}")
    return json.loads(raw)


def percentiles(ns):
    ordered = sorted(ns)
    if not ordered or ordered[0] <= 0:
        raise ValueError("Expected positive matching durations")
    return [ordered[(p * len(ordered) - 1) // 100] / 1e6 for p in (50, 95, 99)]


def slots(arms, names):
    return zip(*(arms[arm] for arm in names), strict=True)


def embedded(panels, names, phase="warm"):
    """Keep the same trial, label and phase across every arm. Count both phases."""
    strict = {arm: 0 for arm in names}
    times = {arm: [] for arm in names}
    total = 0
    for panel in panels.values():
        calls = panel["calls"]
        if set(calls["first"]) != names.keys():
            continue
        for kind, arms in calls.items():
            for slot in slots(arms, names):
                total += 1
                for arm, sample in zip(names, slot, strict=True):
                    strict[arm] += sample[0] == "completed"
                if kind == phase and all(s[0] == "completed" for s in slot):
                    for arm, sample in zip(names, slot, strict=True):
                        times[arm].append(sample[1])
    return [(label, f"{strict[arm]}/{total}", percentiles(times[arm]), None) for arm, label in names.items()]


def first_medians(panels, names):
    """Only place first and repeat medians together for identical trial/label slots."""

    def qualified(arms):
        return [all(s[0] == "completed" for s in slot) for slot in slots(arms, names)]

    for suite, panel in panels.items():
        calls = panel["calls"]
        first, repeat = calls["first"], calls["warm"]
        if names.keys() not in (first.keys(), repeat.keys()):
            continue
        if first.keys() != repeat.keys() or qualified(first) != qualified(repeat):
            raise ValueError(f"Different first and repeat support for {suite}")
    return [times[0] for _, _, times, _ in embedded(panels, names, "first")]


def http(report, common):
    """Eligibility uses the full roster. Latency uses only the six-way intersection."""
    cases = set(common["keys"])
    if cases != set(report["latency_ratios"]["base/candidate"]["all_six"]["by_case"]):
        raise ValueError("Different HTTP cases")
    rows = []
    for arm, label in HTTP.items():
        server = report["servers"][arm]
        service = common["service"][arm]
        if cases.intersection(server["excluded"]) or service["samples"] != 6 * len(cases):
            raise ValueError(f"Different request support for {arm}")
        coverage = f"{server['eligible_cases']}/{server['assigned_cases']}"
        latency = [service[f"p{p}_ns"] / 1e6 for p in (50, 95, 99)]
        rows.append((label, coverage, latency, service["service_qps"]))
    return rows


INK, GRAY, RULE = "#102D40", "#405667", "#CFDBE1"
TEAL, BLUE, FIRST = "#00665E", "#275D94", "#93490D"


def label(x, y, content, size=19, color=INK, weight=400, anchor="start"):
    return (
        f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" '
        f'font-weight="{weight}" text-anchor="{anchor}">{escape(content)}</text>'
    )


def diamond(x, y):
    return f'<path d="M{x} {y - 6}l6 6-6 6-6-6Z" fill="#FAFCFD" stroke="{FIRST}" stroke-width="2.5"/>'


def panel(y, name, rows, ticks, first=None):
    """Plot p50 to p99 on a logarithmic axis. Print all three quantiles."""
    server = rows[0][3] is not None
    if (first is None) != server or (first is not None and len(first) != len(rows)):
        raise ValueError("Expected one first-call median per embedded row only")
    right = 637 if server else 567
    xs = (732, 838, 942, 1040) if server else (794, 918, 1040)

    def x(t):
        if not ticks[0] <= t <= ticks[-1]:
            raise ValueError(f"{t} ms outside axis")
        return round(352 + (right - 352) * math.log(t / ticks[0], ticks[-1] / ticks[0]), 2)

    out = [label(28, y, name, 21, INK, 700)]
    y += 36
    out += [
        label(28, y, "Configuration", 17, GRAY, 600),
        label(313, y, "Eligible" if server else "Matched", 17, GRAY, 600, "end"),
    ]
    titles = ("p50", "p95", "p99", "QPS") if server else ("Repeat p50", "Repeat p95", "Repeat p99")
    if first is not None:
        out.append(label(682, y, "First p50", 17, FIRST, 600, "end"))
    for xx, title in zip(xs, titles, strict=True):
        out.append(label(xx, y, title, 17, GRAY, 600, "end"))
    end = y + 15 + 46 * len(rows)
    for t in ticks:
        xx = x(t)
        out += [
            label(xx, y, f"{t // 1000}k" if t >= 1000 else str(t), 16, GRAY, 400, "middle"),
            f'<path d="M{xx} {y + 11}V{end}" stroke="{RULE}" stroke-dasharray="3 4"/>',
        ]
    for i, (title, verified, times, rate) in enumerate(rows):
        c = TEAL if title.startswith("TripleLight") else BLUE
        cy = y + 36 + i * 46
        lo, hi = x(times[0]), x(times[2])
        axis_y = cy if server else cy + 6
        out += [
            f'<path d="M28 {cy - 23}H1040" stroke="{RULE}"/>',
            label(28, cy + 7, title, 19, c, 600),
            label(313, cy + 7, verified, 19, INK, 400, "end"),
            f'<path d="M{lo} {axis_y}H{hi}m0 -8v16" stroke="{c}" stroke-width="3"/>',
            f'<circle cx="{lo}" cy="{axis_y}" r="6" fill="{c}"/>',
        ]
        if first is not None:
            out.append(diamond(x(first[i]), cy - 9))
            out.append(label(682, cy + 7, f"{first[i]:,.3f}", 19, FIRST, 600, "end"))
        for j, ms in enumerate(times):
            out.append(label(xs[j], cy + 7, f"{ms:,.3f}", 19, INK, 400 if j else 700, "end"))
        if server:
            out.append(label(xs[3], cy + 7, f"{rate:.3f}", 19, INK, 400, "end"))
    out.append(f'<path d="M28 {end}H1040" stroke="{RULE}"/>')
    return out


def legend(paired_axis, first):
    if paired_axis:
        return [label(1040, 41, "Peer / TripleLight · log scale", 18, GRAY, 600, "end")]
    items = [diamond(553, 34), label(568, 41, "First p50", 18, FIRST, 600)] if first else []
    return items + [
        '<path d="M805 34H865m0 -8v16" stroke="#405667" stroke-width="3"/>',
        '<circle cx="805" cy="34" r="6" fill="#405667"/>',
        label(791, 41, "Repeat p50" if first else "p50", 18, GRAY, 600, "end"),
        label(876, 41, "p99", 18, GRAY, 600),
        label(1040, 41, "ms · log scale", 18, GRAY, 400, "end"),
    ]


def figure(title, subtitle, parts, footnotes, height, paired_axis=False, first=False):
    key = (
        "Points mark median ratios and lines span six blocks."
        if paired_axis
        else "Dots mark p50 and bars end at p99."
    )
    if first:
        key = "Diamonds mark first p50. Repeat calls use dots at p50 and bars to p99."
    return frame(title, subtitle, parts, footnotes, height, key, legend(paired_axis, first))


def frame(title, subtitle, parts, footnotes, height, key, legend_items):
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1068 {height}" '
        f'width="1068" height="{height}" role="img" aria-labelledby="title description">',
        f'<title id="title">{escape(title)}</title>',
        f'<desc id="description">{escape(subtitle)} {key} ' + escape(" ".join(footnotes)) + "</desc>",
        '<g font-family="Arial, Helvetica, sans-serif">',
        f'<rect width="1068" height="{height}" rx="15" fill="#FAFCFD"/>',
        label(28, 44, title, 30, INK, 700),
        label(28, 77, subtitle, 20, GRAY),
        *legend_items,
        f'<path d="M28 100H1040" stroke="{RULE}" stroke-width="2"/>',
    ]
    for part in parts:
        out.extend(part)
    for i, note in enumerate(footnotes):
        out.append(label(28, height - 54 + i * 28, note, 18, GRAY))
    return "\n".join(out + ["</g>", "</svg>", ""])


def paired():
    """Owned Rust and HTTP on 10M-scale graphs, with a fresh baseline per peer."""
    entries = {
        p.parent.name: p.read_bytes() for p in sorted((REPORTS / "vldb-wave50").glob("*/summary.json"))
    }
    data = b"".join(k.encode() + b"\0" + v for k, v in entries.items())
    if hashlib.sha256(data).hexdigest() != "495e7f42446fc02184cd39154819dbe8d5f9dcc26b3d088091db9cfde0562435":
        raise ValueError("Wave 50 input changed")
    parts = []
    graphs = {"bsbm-pc28500": "BSBM", "lubm100": "LUBM", "watdiv-sf100": "WatDiv"}
    for mode, peers in (
        ("owned", ["oxigraph"]),
        ("http", ["oxigraph", "fuseki", "qlever"]),
    ):
        y = 137 if mode == "owned" else 371
        title = (
            "Embedded Rust   /   owned RDF terms"
            if mode == "owned"
            else "HTTP server   /   complete JSON responses"
        )
        parts.append(label(28, y, title, 21, INK, 700))
        y += 34
        parts.extend(
            [
                label(28, y, "Workload", 17, GRAY, 600),
                label(163, y, "Peer", 17, GRAY, 600),
            ]
        )
        for xx, heading in [(758, "Ratio"), (899, "TripleLight ms"), (1040, "Peer ms")]:
            parts.append(label(xx, y, heading, 17, GRAY, 600, "end"))

        def x(ratio):
            return round(325 + 355 * math.log(ratio, 40), 2)

        for tick in (1, 2, 5, 10, 20, 40):
            xx = x(tick)
            parts += [
                label(xx, y, str(tick), 16, GRAY, 400, "middle"),
                f'<path d="M{xx} {y + 11}v{132 * len(peers)}" stroke="{RULE}" stroke-dasharray="3 4"/>',
            ]
        y += 33
        for graph, title in graphs.items():
            for peer in peers:
                key = f"{graph}-{peer}-{mode}"
                if key == "bsbm-pc28500-qlever-http":
                    key += "-meta"
                summary = json.loads(entries[key])
                parts.extend(
                    [
                        f'<path d="M28 {y - 21}H1040" stroke="{RULE}"/>',
                        label(28, y + 7, title, 19, INK, 600),
                        label(163, y + 7, HTTP[peer], 19),
                    ]
                )
                if summary["complete"]:
                    metrics = summary["all_labels"]
                    timing = metrics["suite_ms"]
                    geo = metrics["geomean_ratio"]
                    low, mid, high = (x(geo[k]) for k in ("low", "median", "high"))
                    parts += [
                        f'<path d="M{low} {y}H{high}m0 -7v14M{low} {y - 7}v14" stroke="{BLUE}" stroke-width="3"/>',
                        f'<circle cx="{mid}" cy="{y}" r="4.5" fill="{TEAL}"/>',
                        label(758, y + 7, f"{geo['median']:.2f}×", 19, TEAL, 700, "end"),
                    ]
                    for xx, arm in [(899, "triplelight"), (1040, peer)]:
                        ms = timing[arm]["median"]
                        parts.append(label(xx, y + 7, f"{ms:,.3f}", 19, INK, 400, "end"))
                else:
                    count = len({v["name"] for v in summary["failures"]})
                    parts.append(
                        label(
                            325,
                            y + 7,
                            f"No timing. {count} of 20 queries had different answers.",
                            18,
                            "#93490D",
                            600,
                        )
                    )
                y += 44
            parts.append(f'<path d="M28 {y - 21}H1040" stroke="{RULE}"/>')
    return figure(
        "Paired runs on larger graphs",
        "Each row compares a peer with its own TripleLight run. Ratios above one favor TripleLight.",
        [parts],
        [
            "The dot marks the median of six per-block geometric means of paired request ratios. Lines span the six blocks.",
            "Time columns show median suite totals. Their quotient differs from the geometric mean. OS pages may be warm.",
        ],
        917,
        paired_axis=True,
    )


def coverage():
    """The accessible table is the source for all historical and untimed studies."""
    guide = (ROOT / "docs/competitors.md").read_text(encoding="utf-8")
    header = "| System or binding | Embedded | HTTP | Scope |"
    _, table = guide.split(header + "\n")
    colors = {
        "Chart": (TEAL, "#D6F1EC"),
        "Timed": (BLUE, "#E1EDFA"),
        "Checked": (GRAY, "#EDF1F5"),
        "Stopped": ("#87410B", "#FFEDD9"),
        "Excluded": ("#654B68", "#F3E8F5"),
    }
    parts = [
        label(28, 134, "System or binding", 18, GRAY, 600),
        label(400, 134, "Embedded", 18, GRAY, 600, "middle"),
        label(551, 134, "HTTP", 18, GRAY, 600, "middle"),
        label(637, 134, "Scope", 18, GRAY, 600),
    ]
    y = 168
    for line in table.split("\n\n")[0].splitlines()[1:]:
        name, local, server, scope = (s.strip() for s in line.strip("|").split("|"))
        parts += [
            f'<path d="M28 {y - 20}H1040" stroke="{RULE}"/>',
            label(28, y + 6, name, 18, INK, 600),
            label(637, y + 6, scope, 18),
        ]
        for x, status in ((400, local), (551, server)):
            if status == "—":
                parts.append(label(x, y + 6, status, 18, GRAY, 400, "middle"))
            else:
                fg, bg = colors[status]
                parts += [
                    f'<rect x="{x - 64}" y="{y - 15}" width="128" height="30" rx="6" fill="{bg}"/>',
                    label(x, y + 6, status, 18, fg, 600, "middle"),
                ]
        y += 40
    parts.append(f'<path d="M28 {y - 20}H1040" stroke="{RULE}"/>')
    return frame(
        "Coverage by interface",
        "Each cell summarizes the available studies. A dash means no result for this interface.",
        [parts],
        [
            "Chart marks the three primary plots. Timed marks earlier studies. Checked includes passing and failing tests.",
            "Stopped marks a blocked run. Excluded marks a license decision. Workloads and answer checks vary by study.",
        ],
        y + 64,
        "See the accompanying table for all systems, evidence and limitations.",
        [],
    )


def charts():
    panels = read("embedded-controls-01/receipt.json")["panels"]
    common = read("system-peers-01/semantics.json")["repair"]["common"]
    service = http(read("system-peers-01/repair/report.json"), common)
    yield (
        "embedded",
        figure(
            "Embedded query latency",
            "First call and one repeat per label and trial. Compare within each panel. File pages may already be cached.",
            [
                panel(
                    139,
                    "Generated   /   6 of 10 query labels · 5 distinct texts · 12 calls per phase and configuration",
                    embedded(panels, GENERATED),
                    [10, 100, 1000, 10000, 100000],
                    first=first_medians(panels, GENERATED),
                ),
                panel(
                    476,
                    "Python JSON   /   74 of 74 labels · 72 distinct texts · 148 calls per phase and binding",
                    embedded(panels, CAPTURED),
                    [0.1, 1, 10, 100, 1000, 10000, 100000],
                    first=first_medians(panels, CAPTURED),
                ),
            ],
            [
                "Match counts span both phases. Times use only labels matched by every configuration in the panel.",
                "The top group includes owned Rust terms, Python iteration and SQL translations. The lower group returns JSON.",
            ],
            713,
            first=True,
        ),
    )
    yield (
        "http",
        figure(
            "HTTP latency after warmup",
            "Each shared SELECT had one warmup and three timed POSTs on each of two server starts.",
            [
                panel(
                    139,
                    "8 of 63 cases   /   6 of 7 graphs · 48 timed requests per configuration",
                    service,
                    [0.5, 1, 5, 10, 50, 200],
                )
            ],
            [
                "Eligibility is per server. Times and QPS use only the eight shared SELECTs. No COUNT qualified on all six.",
                "One client reads each response in full. QPS excludes QLever cache clearing. Here p99 equals the maximum.",
            ],
            557,
        ),
    )
    yield "paired", paired()
    yield "coverage", coverage()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    for key, text in charts():
        path = ASSETS / f"comparison-{key}.svg"
        expected = text.encode("utf-8")
        if args.write:
            path.write_bytes(expected)
        elif not path.exists() or path.read_bytes() != expected:
            raise SystemExit(f"Stale figure {path.name}")
        print(hashlib.sha256(expected).hexdigest(), path.name)


if __name__ == "__main__":
    main()
