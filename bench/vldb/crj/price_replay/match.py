"""Cross-panel comparability and logical equality of repeated meeting cases."""

if __package__:
    from .oracle import VERSIONS, expect, same
else:
    from oracle import VERSIONS, expect, same


PANEL, CAP, ONLINE = "price-panel-1", "price-cap-1", "price-online-1"
EXPECTED = {(schema, v) for schema, versions in VERSIONS.items() for v in versions}
BRIDGES = (
    ((PANEL, 11), (CAP, 11), 18),
    ((CAP, 13), (ONLINE, 13), 20),
    ((ONLINE, 14), (ONLINE, 15), 32),
)
ERRORS = (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError, StopIteration)


def clock_rows(report):
    rows = {(j["case"], j["side"]): j for j in report["results"] if j["meeting"]}
    same(len(rows), sum(j["meeting"] for j in report["results"]), "duplicate meeting cell")
    return rows


def bridge(left, right, count):
    """Check a nested domain of the same policy or its v15 posting implementation."""
    before, after = clock_rows(left), clock_rows(right)
    same(len(before), count, "bridge coverage")
    expect(before.keys() <= after.keys(), "missing repeated demand")
    links = []
    for cell in sorted(before):
        a, b = before[cell], after[cell]
        for field in (
            "query_sha256",
            "component_sha256",
            "named_sha256",
            "work",
            "optimum",
            "posting_heads",
            "visits",
            "extensions",
            "reasons",
        ):
            same(a[field], b[field], f"{cell} {field}")
        common_meter = {k: v for k, v in b["meter"].items() if not k.startswith("posting_")}
        same(a["meter"], common_meter, f"{cell} common counters")
        numeric = a["numeric_sha256"] == b["numeric_sha256"]
        # Inserting the SCC ahead of threshold and tie moves only their demand IDs.
        shifted = left["version"] == 11 and cell[0] in ("threshold", "tie")
        same(numeric, not shifted, f"{cell} unexpected ID pattern")
        links.append(
            dict(
                case=cell[0],
                side=cell[1],
                numeric_equal=numeric,
                query_sha256=a["query_sha256"],
                component_sha256=a["component_sha256"],
                named_sha256=a["named_sha256"],
            )
        )
    return dict(
        versions=[left["version"], right["version"]],
        count=count,
        numeric_equal=sum(x["numeric_equal"] for x in links),
        links=links,
    )


def compare(reports):
    by_key = {(r["source_schema"], r["version"]): r for r in reports}
    expect(
        len(reports) == len(by_key) and by_key.keys() == EXPECTED, "incomplete or repeated matrix"
    )
    expect(
        all(
            not r["tiny_failed"]
            and len(r["results"]) == r["tiny"]
            and all(j["ok"] for j in r["results"])
            for r in reports
        ),
        "a tiny replay failed",
    )
    for field in ("plan_sha256", "seal"):
        same(len({r[field] for r in reports}), len(reports), "repeated " + field)
    for field in ("engine", "controls_sha256"):
        for report in reports[1:]:
            same(report[field], reports[0][field], "matrix " + field)
    for schema, versions in VERSIONS.items():
        reference = by_key[schema, versions[0]]
        for v in versions[1:]:
            for field in ("layout_sha256", "graph", "tickets_sha256", "inputs_sha256"):
                same(by_key[schema, v][field], reference[field], f"{schema} v{v} {field}")

    queries, optima = {}, {}
    for report in reports:
        for row in report["results"]:
            key = row["case"], row["side"]
            query = [row["query_sha256"], row["component_sha256"]]
            same(query, queries.setdefault(key, query), f"{key} input")
            key += (row["meeting"],)
            same(row["optimum"], optima.setdefault(key, row["optimum"]), f"{key} optimum")
    links = [bridge(by_key[a], by_key[b], n) for a, b, n in BRIDGES]
    totals = {k: sum(r[k] for r in reports) for k in ("tiny", "scheduled", "slots")}
    same(totals, dict(tiny=280, scheduled=402, slots=864), "registered denominator")
    return dict(
        engine=reports[0]["engine"],
        stamp_count=sum(r["stamp_present"] for r in reports),
        totals=totals,
        comparisons=sum(b["count"] for b in links),
        bridges=links,
    )
