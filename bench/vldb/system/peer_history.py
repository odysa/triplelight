"""Reproduce two historical charts from the published timing tables."""

import argparse
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from peer_charts import ASSETS, BLUE, GRAY, INK, ROOT, RULE, TEAL, frame, label

AMBER = "#8A440D"
OVERVIEW = ROOT / "docs/benchmark-overview.md"
FULL = ROOT / "docs/benchmarks.md"
REPORT = ROOT / "docs/report/evaluation.md"


def table(doc, names):
    """Select an entire table by its unique column headings."""
    header = "| " + " | ".join(names).lstrip() + " |"
    _, body = doc.read_text(encoding="utf-8").split(header + "\n")
    rows = []
    for line in body.splitlines()[1:]:
        if not line.startswith("|"):
            break
        cells = [s.strip().replace("**", "") for s in line.strip().strip("|").split("|")]
        if len(cells) != len(names):
            raise ValueError(line)
        rows.append(cells)
    if not rows:
        raise ValueError(header)
    return rows


def series(doc, names, prefixes, titles, parse):
    rows = table(doc, names)
    if len(rows) != len(prefixes):
        raise ValueError("Workload roster changed")
    by_name = {}
    for prefix in prefixes:
        (selected,) = (r for r in rows if r[0].startswith(prefix))
        by_name[prefix] = selected[1:]
    return [
        (title, [parse(x) for x in cells])
        for title, cells in zip(titles, zip(*by_name.values(), strict=True), strict=True)
    ]


def passes(cell):
    if cell in {"not ranked: qualification incomplete", "no total: qualification incomplete"}:
        return "Incomplete"
    if cell == "no total: incomplete, and collected answers failed gates":
        return "Wrong / partial"
    if cell == "excluded":
        return "Excluded"
    pair, suffix = cell.split(" s")
    if suffix not in {"", " (standalone)"}:
        raise ValueError(cell)
    first, second = pair.split(" / ")
    return first, second


def medians(cell):
    if cell == "not built":
        return "No build"
    return (cell.split(" / ")[0],)


def embedded_sessions():
    # The overview reports totals in seconds. Keep its two pass columns and
    # the separate API, runtime and storage groups, including standalone runs.
    groups = [
        (
            "Python · disk",
            ("TripleLight", "DuckDB (SQL baseline)", "pyoxigraph"),
            ("TripleLight", "DuckDB SQL", "PyOxigraph"),
        ),
        (
            "Python · memory",
            ("TripleLight in-memory", "pyoxigraph in-memory", "DuckDB in-memory (SQL baseline)"),
            ("TripleLight", "PyOxigraph", "DuckDB SQL"),
        ),
        ("Node.js · disk", ("TripleLight", "quadstore + Comunica"), ("TripleLight", "quadstore + Comunica")),
        ("Node.js · memory only", ("oxigraph JS",), ("Oxigraph JS",)),
        ("Node.js · memory", ("TripleLight in-memory", "oxigraph JS (WASM)"), ("TripleLight", "Oxigraph JS")),
        (
            "Java · disk and memory",
            (
                "Jena TDB2 (disk)",
                "RDF4J NativeStore (disk)",
                "RDF4J LMDBStore (disk)",
                "RDF4J MemoryStore (in memory)",
            ),
            ("Jena TDB2", "RDF4J NativeStore", "RDF4J LMDBStore", "RDF4J MemoryStore"),
        ),
        ("Java · read only", ("HDT 3.0.10 / Jena 4.3.2",), ("HDT with Jena",)),
    ]
    for name, headings, titles in groups:
        rows = series(OVERVIEW, ("Workload", *headings), ("LUBM-", "WatDiv", "BSBM BI"), titles, passes)
        yield name, rows


def ladybug():
    return series(
        FULL,
        (
            "Total (ms)",
            "TripleLight (Python objects)",
            "Ladybug, generic RDF mapping",
            "Ladybug, LUBM-tuned schema",
        ),
        ("LUBM-", "BSBM-"),
        ("TripleLight", "LadybugDB generic", "LadybugDB tuned"),
        medians,
    )


def jena_sessions():
    doc = ROOT / "docs/rdfs-shacl-laptop-v1/README.md"
    cols = ("TripleLight ms", "Jena ms", "TripleLight / Jena")
    tables = [table(doc, (header, *cols)) for header in ("Inferred LUBM queries", "SHACL validation only")]

    def timings(name, position):
        (data,) = (r for r in tables[0] + tables[1] if r[0] == name)
        return (data[position],)

    for scale in ("LUBM-1", "LUBM-10"):
        yield (
            scale,
            [
                (
                    title,
                    [
                        timings(scale + suffix, position)
                        for suffix in ("", " conforming", " deliberate violations")
                    ],
                )
                for position, title in enumerate(("TripleLight", "Jena"), 1)
            ],
        )


def http_sessions():
    base = ("TripleLight memory", "TripleLight disk")
    for study, systems in [
        ("Round 5 · macOS", (*base, "RDF4J memory", "RDF4J native", "Jena TDB2", "Oxigraph")),
        ("Round 8 · Linux VM", (*base, "Virtuoso 7", "QLever")),
    ]:
        rows = series(REPORT, ("", *systems), ("LUBM-", "WatDiv-", "BSBM-"), systems, medians)
        yield study, rows


def large_graphs():
    systems = ("TripleLight disk", "Virtuoso 7", "QLever")
    rows = {label: values for label, *values in table(REPORT, ("", *systems))}
    columns = [
        rows[key]
        for key in (
            "LUBM-1000 total / geomean (ms)",
            "LUBM-1000 without Q6, Q14",
            "BSBM-100M total / geomean (ms)",
        )
    ]
    if not columns[0][1].split(" / ")[0].endswith("*"):
        raise ValueError("Review the Virtuoso truncation")
    result = []
    for system, cells in zip(systems, zip(*columns, strict=True), strict=True):
        values = [medians(cell) for cell in cells]
        if system == "Virtuoso 7":
            values[0] = "Truncated"
        result.append((system, values))
    return result


def business_intelligence():
    header = ("", "Pass 1 (s)", "Pass 2 (s)")
    small = table(FULL, (*header, "Primary answer check", "COUNT int = integer", "Value-only check"))
    large = table(FULL, (*header, "Primary", "COUNT int = integer", "Value-only", "Peak cgroup memory"))
    rows = []
    names = ("TripleLight", "QLever", "DuckDB 2.0.0 (hand-written SQL)")
    for name, left, right in zip(names, small, large, strict=True):
        primary = ("9 / 60", "25 / 60") if name == "QLever" else ("60 / 60", "60 / 60")
        if (left[0], right[0]) != (name, name) or (left[3], right[3]) != primary:
            raise ValueError("BI engine or primary check changed")
        if left[5] != "60 / 60" or right[5] != "60 / 60":
            raise ValueError("Incomplete BI value check")
        label = {"QLever": "QLever (value only)", names[-1]: "DuckDB SQL"}.get(name, name)
        rows.append((label, [tuple(left[1:3]), tuple(right[1:3])]))
    return rows


def http_aggregates():
    rows = table(
        FULL,
        (
            "",
            "Pass 1 (s)",
            "Pass 2 (s)",
            "LUBM (s)",
            "WatDiv (s)",
            "Primary check",
            "COUNT int = integer",
            "Peak cgroup memory",
        ),
    )
    result = []
    for system, first, second, lubm, watdiv, strict, relaxed, _ in rows:
        if relaxed != "72 / 72" or strict != ("0 / 72" if system == "QLever" else "72 / 72"):
            raise ValueError("Aggregate checks changed")
        name = "DuckDB SQL" if system.startswith("DuckDB ") else system
        if strict != relaxed:
            name += " (relaxed)"
        result.append((name, [(first, second), tuple(lubm.split(" / ")), tuple(watdiv.split(" / "))]))
    return result


def bars(x, y, width, values, bottom):
    """The marker at the end of each bar is its absolute time on a log scale."""
    if isinstance(values, str):
        return [label(x + width - 4, y + 6, values, 17, AMBER, 600, "end")]
    space = width - 150 if len(values) == 2 else width - 98
    parts = []
    for i in range(5):
        tick = x + space * i / 4
        parts.append(f'<path d="M{tick} {y - 10}v20" stroke="{RULE}"/>')
    for i, value in enumerate(values):
        number = float(value.replace(",", ""))
        if not bottom <= number <= bottom * 10000:
            raise ValueError("Out of range: " + value)
        length = round(math.log10(number / bottom) * space / 4, 2)
        yy = y + (i * 10 - 5 if len(values) == 2 else 0)
        color = (TEAL, BLUE)[i]
        parts += [
            f'<path d="M{x} {yy}h{length}" stroke="{color}" stroke-width="3"/>',
            f'<circle cx="{x + length}" cy="{yy}" r="3.5" fill="{color}"/>',
        ]
    parts.append(label(x + width - 4, y + 6, " / ".join(values), 17, INK, 600, "end"))
    return parts


def group(parts, y, name, columns, rows, lower):
    xs = (290, 544, 798) if len(columns) == 3 else (290, 675)
    width = 246 if len(columns) == 3 else 370
    parts.append(f'<rect x="20" y="{y}" width="1028" height="34" rx="4" fill="#E5EEF3"/>')
    parts.append(label(28, y + 23, name, 19, INK, 700))
    for x, title in zip(xs, columns, strict=True):
        parts.append(label(x + width - 4, y + 23, title, 18, INK, 600, "end"))
    y += 34
    for system, cells in rows:
        parts.append(label(28, y + 25, system, 18, INK, 500))
        for x, value in zip(xs, cells, strict=True):
            parts.extend(bars(x, y + 19, width, value, lower))
        y += 38
        parts.append(f'<path d="M28 {y}H1040" stroke="{RULE}"/>')
    return y + 12


def key(parts, y, text):
    parts.append(label(28, y + 22, text, 18, GRAY, 600))
    return y + 38


def two_runs():
    return [
        label(1040, 43, "Pass 1 (upper) / pass 2 (lower)", 18, GRAY, 600, "end"),
        '<path d="M729 32h39" stroke="#00665E" stroke-width="3"/>',
        '<path d="M729 42h29" stroke="#275D94" stroke-width="3"/>',
    ]


def embedded():
    parts = []
    y = key(parts, 103, "Total seconds per pass · Log ticks at 0.1, 1, 10, 100 and 1,000 s · Lower is better")
    for title, rows in embedded_sessions():
        y = group(parts, y, title, ("LUBM · 30", "WatDiv · 42", "BI 10M · 45"), rows, 0.1)
    y = key(
        parts,
        y,
        "Different workloads below · Sum of query medians · Log ticks at 10, 100, 1k, 10k and 100k ms",
    )
    y = group(parts, y, "Python · graph mapping", ("LUBM · 14", "BSBM Explore · 20"), ladybug(), 10)
    y = key(parts, y, "RDFS suite and SHACL validation · Log ticks at 1, 10, 100, 1k and 10k ms")
    for name, rows in jena_sessions():
        y = group(parts, y, name, ("RDFS · 14", "Conforming", "Violations"), rows, 1)
    return frame(
        "Earlier embedded studies",
        "Each shaded heading starts a separate group. Compare the same column within a group only.",
        [parts],
        [
            "Aggregate checks allowed two COUNT types. BI allowed numeric rounding. Missing totals stay unranked.",
            "Jena reused indexes during validation. TripleLight rebuilt them. See the guide for retries and standalone runs.",
        ],
        y + 70,
        "Seconds for the first seven groups. The mapping and validation studies use milliseconds.",
        two_runs(),
    )


def servers():
    parts = []
    y = key(parts, 103, "Sum of query medians · Log ticks at 20, 200, 2k, 20k and 200k ms · Lower is better")
    for title, rows in http_sessions():
        y = group(parts, y, title, ("LUBM · 14", "WatDiv · 20", "BSBM Explore · 20"), rows, 20)
    y = key(
        parts,
        y,
        "Rounds 11 and 12 · Same scale above · LUBM subset omits Q6 and Q14 · Each graph ran separately",
    )
    y = group(
        parts, y, "Linux VM · 100–140M", ("LUBM · 14", "LUBM · 12", "BSBM Explore · 20"), large_graphs(), 20
    )
    y = key(
        parts,
        y,
        "QLever needed integer type normalization on BSBM Explore. Virtuoso truncated Q6 and Q14 on LUBM-1000.",
    )
    y = key(
        parts,
        y,
        "Separate analytical studies · Total seconds by pass · Log ticks at 0.1, 1, 10, 100 and 1,000 s",
    )
    y = group(
        parts, y, "Linux VM · aggregates", ("All · 72", "LUBM · 30", "WatDiv · 42"), http_aggregates(), 0.1
    )
    y = group(parts, y, "Linux VM · BI", ("10M · 45", "98.9M · 45"), business_intelligence(), 0.1)
    return frame(
        "Earlier HTTP studies",
        "Compare systems within each column and group. The bottom two groups use seconds per pass.",
        [parts],
        [
            "Earlier rounds erased blank node labels. BI allowed rounding. QLever also needed value-only checks on BI.",
            "QLever matched 0/72 exact aggregate answers and 72/72 with two COUNT types allowed. DuckDB used SQL.",
        ],
        y + 72,
        "Rounds 5 to 12 give milliseconds. The paired bars below use seconds for pass one and pass two.",
        two_runs(),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    for target, make in [("embedded", embedded), ("http", servers)]:
        path = ASSETS / f"history-{target}.svg"
        chart = make().encode()
        if args.write:
            path.write_bytes(chart)
        if chart != path.read_bytes():
            raise SystemExit(f"Stale figure {path.name}")


if __name__ == "__main__":
    main()
