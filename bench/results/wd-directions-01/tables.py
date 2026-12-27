"""A compact view of a replayed report. Counts exclude no scheduled assignment."""

from campaign import ORDER
from profiles import MODES, SLOTS


def table(header, rows):
    yield "| " + " | ".join(header) + " |"
    yield "| " + " | ".join(["---"] + ["---:"] * (len(header) - 1)) + " |"
    for row in rows:
        yield "| " + " | ".join("—" if value is None else str(value) for value in row) + " |"
    yield ""


def lines(report, pin):
    yield "# WDBench direction controls"
    yield ""
    yield f"Replay lock `{pin}`."
    yield ""
    yield (
        f"{report['attempted']:,} of {report['scheduled']:,} requests attempted. "
        f"Each sweep has {report['primary_cases']:,} isolated V3 references."
    )
    if report["problems"]:
        yield ""
        yield "**Review required.** See `problems` in the verified summary for unresolved evidence or answers."
    yield ""
    yield "## All assignments"
    yield ""
    scores = {k: report["runs"][k]["all"] for k in ORDER}
    labels = sorted({label for s in scores.values() for label in s["outcomes"]})
    yield from table(
        ["Slot", "Scheduled", *labels],
        ([k, s["selected"], *(s["outcomes"].get(label, 0) for label in labels)] for k, s in scores.items()),
    )
    for mode in MODES:
        common = report["common"][mode]
        yield f"## {mode.upper()} common verified requests"
        yield ""
        yield (
            "Native clocks use the same " + str(common["common"]) + " cases across all seven arms. "
            "Losses and gains relative to baseline use the entire schedule."
        )
        yield ""
        rows = []
        for name in SLOTS[mode]:
            clock = common["verified_clocks"][name]["native"]["clock_ns"]
            pair = report["pairs"].get("baseline-" + mode + "/" + name)
            delta = [None] * 5
            if pair:
                group = pair["verified_seven"]
                delta = [
                    pair["matches"]["lost"],
                    pair["matches"]["gained"],
                    group["right_minus_left_ns"]["p95"],
                    len(group["right_over_1_5x"]),
                    group["zero_clock_pairs"],
                ]
            rows.append([name, clock["p50"], clock["p95"], clock["p99"], *delta])
        yield from table(
            ["Slot", "p50 ns", "p95 ns", "p99 ns", "Lost", "Gained", "p95 Δ ns", ">1.5×", "Zero pairs"], rows
        )
    yield "## Path screens"
    yield ""
    yield (
        "Each row counts unique cases. Screens overlap. Eligibility comes from the historical observer. "
        "The timing campaign has no dispatch traces."
    )
    yield ""
    view = report["shapes"]

    def row(name, cell, primary):
        common = dict(zip(view["columns"]["common_verified"], cell["common_verified"], strict=True))
        return [
            name,
            cell["cases"],
            primary["cases"] if primary else 0,
            common["ids"],
            common["http"],
            common["both"],
        ]

    groups = [row("All", view["all"], view["primary_only"]["all"])]
    for family in ("paths", "c2rpqs"):
        if family in view["families"]:
            groups.append(row(family, view["families"][family], view["primary_only"]["families"].get(family)))
    for axis in ("prefix_product", "anchor_product", "reverse_star", "forced_reverse_star", "historical_crj"):
        groups.append(row(axis, view["overlapping"][axis], view["primary_only"]["overlapping"][axis]))
    for name, cell in sorted(view["overlapping"]["demand"].items()):
        groups.append(row(name, cell, view["primary_only"]["overlapping"]["demand"].get(name)))
    yield from table(["Screen", "Cases", "Primary V3", "IDs common", "HTTP common", "Both common"], groups)
    yield (
        "The difference Δ is right minus baseline for each case. The threshold tests "
        "2 × right > 3 × baseline on integer nanoseconds. One sweep per slot cannot separate "
        "policy effects from order, cache or worker restarts."
    )
