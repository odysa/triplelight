"""Replay the A119 reader experiment without access to the private operands."""

from collections import defaultdict
from fractions import Fraction
import math

from common import check, close, paired, uint
from a119_design import CALLS, GRAPHS, META, groups, plan, schedule, sequence, validate_process

CONTRASTS = (("A118", "A117"), ("A118", "Auto"), ("A117", "Auto"))
GUARDS = (
    "count",
    "seek",
    "range",
    "join",
    "probe",
    "scan",
    "roof",
    "query/wall_ns",
    "query/open_ns",
    "build/ingest_ns",
)


def batches(rows, graph, cells, block, label):
    paid = calls = 0
    totals = defaultdict(lambda: [0, 0, Fraction(0)])
    for expected, (n, r, output) in sequence(graph, cells, block):
        record = next(rows, None)
        check(record is not None and len(record) == 6 and all(map(uint, record[2:])), "A batch")
        check(record[:5] == [label, expected, n, r, output * r] and record[5] > 0, "A assignment")
        paid += record[5]
        calls += n * r
        for metric in groups(expected):
            z = totals[metric]
            z[0] += n
            z[1] += output
            z[2] += Fraction(record[5], r)
    check(calls == CALLS[graph], "calls including auxiliary passes")
    for name, n in {
        "count": 720,
        "seek": 2880,
        "range": 960,
        "join": 576,
        "mixed": 5136,
        "primary_grouped": 5136,
        "pressure": 24,
        "scan": 54,
        "probe": 480,
        "seek/o/0": 320,
        "seek/o/0/actual": 160,
    }.items():
        check(totals[name][0] == n, "group denominator")
    return paid, totals


def reconstruct(data):
    procs = data["processes"]
    check(len(procs) == 74 and len(data["batches"]) == 6516, "A clock census")
    check(set(data["coverage"]) == set(GRAPHS), "A populations")
    designs = {}
    for i, g in enumerate(GRAPHS):
        validate_process(procs[i], "truth." + g, "truth", g)
        designs[g] = plan(g, data["coverage"][g])
    rows = iter(data["batches"])
    values = {}
    for (label, phase, block, g, arm), p in zip(schedule(), procs[2:], strict=True):
        paid = None
        if phase == "query":
            paid, totals = batches(rows, g, designs[g], block, label)
            for metric, (n, out, value) in totals.items():
                values[g, metric, arm, block] = ("ns", n, out, value)
        validate_process(p, label, phase, g, arm, paid, procs[GRAPHS.index(g)]["bytes"])
        charges = {key: p[key] for key in META[phase].split() if key not in ("rows", "requests")}
        charges.update(wall_ns=p["wall_ns"], rss=p["rss"], cpu_ns=p["user_ns"] + p["system_ns"])
        for key, value in charges.items():
            unit = "ns" if key.endswith("_ns") else "bytes"
            n = p["rows"] if phase == "build" and unit == "ns" else 1
            values[g, phase + "/" + key, arm, block] = (unit, n, 0, value)
    check(next(rows, None) is None and len(values) == 14976, "A cost roster")
    return values


def verify_row(actual, expected):
    check(actual.keys() == expected.keys(), "A report fields")
    for field, v in expected.items():
        if isinstance(v, (Fraction, float)):
            close(actual[field], v, field)
        else:
            check(actual[field] == str(v), field)


def scores(values, graph, metric, arm, baseline):
    records = [[values[graph, metric, who, i] for i in range(6)] for who in (arm, baseline)]
    check(len({v[:3] for series in records for v in series}) == 1, "A denominators")
    unit, n, out = records[0][0][:3]
    x, y = ([v[3] for v in series] for series in records)
    comparison = paired(x, y)
    ratios = comparison["ratios"]

    def gm(numbers):
        return math.prod(float(v) for v in numbers) ** (1 / len(numbers))

    means = [gm(ratios[:k] + ratios[k + 1 :]) for k in range(6)]
    mean = gm(ratios)
    row = dict(
        graph=graph,
        metric=metric,
        arm=arm,
        baseline=baseline,
        unit=unit,
        n=n,
        emitted=out,
        gm=mean,
        margin_pct=100 * (1 - mean),
        median=comparison["paired_median"],
        wins=comparison["wins"],
        over_1p5=sum(r > 1.5 for r in ratios),
        leave_min=min(means),
        leave_max=max(means),
        ratio_sums=comparison["total_ratio"],
        cand_mean=sum(x) / (6 * n),
        base_mean=sum(y) / (6 * n),
        cand_max=max(x),
        base_max=max(y),
        cand_rate=6e9 * n / sum(x) if unit == "ns" else "-",
        base_rate=6e9 * n / sum(y) if unit == "ns" else "-",
    )
    row.update({"ratio_" + str(j): r for j, r in enumerate(ratios)})
    return row, comparison


def decision(contrasts):
    result = {}
    for graph in GRAPHS:
        rows = {
            row["metric"]: row
            for row, _ in contrasts
            if row["graph"] == graph and (row["arm"], row["baseline"]) == CONTRASTS[0]
        }
        reasons = []
        for key, limit in (("seek/o/0/actual", 0.90), ("seek/o/0", 0.95)):
            if rows[key]["gm"] > limit or rows[key]["wins"] < 5:
                reasons.append("target:" + key)
        for key in ("mixed", *GUARDS):
            if rows[key]["gm"] > (1.05 if key == "mixed" else 1.10):
                reasons.append("guard:" + key)
        for key in ("query/rss", "build/rss"):
            c = rows[key]
            if c["cand_max"] - c["base_max"] > max(c["base_max"] / 10, 2**20):
                reasons.append("memory:" + key)
        for key, c in rows.items():
            if key.startswith("cell/") and not key.startswith("cell/pressure") and c["gm"] > 1.5:
                reasons.append("tail:" + key)
        result[graph] = dict(qualified=not reasons, reasons=reasons)
    result["decision"] = "further testing only" if all(v["qualified"] for v in result.values()) else "hold"
    return result


def replay(data):
    check(
        set(data)
        == {"processes", "batches", "coverage", "decision", "attempts", "costs", "ratios", "tails"}
        and data["attempts"] == ["identity_refused_before_timing", "complete"],
        "A attempt roster",
    )
    values = reconstruct(data)
    for (g, k, a, i), actual in zip(sorted(values), data["costs"], strict=True):
        unit, n, emitted, v = values[g, k, a, i]
        verify_row(
            actual,
            dict(graph=g, metric=k, arm=a, block=i, unit=unit, n=n, emitted=emitted, normalized_cost=v),
        )
    comparisons = [
        scores(values, g, k, a, b) for g, k in sorted({x[:2] for x in values}) for a, b in CONTRASTS
    ]
    for (row, _), saved in zip(comparisons, data["ratios"], strict=True):
        verify_row(saved, row)
    tails = [
        row
        for row, _ in comparisons
        if row["metric"].startswith("cell/") and (row["gm"] > 1.5 or row["over_1p5"])
    ]
    for row, saved in zip(tails, data["tails"], strict=True):
        verify_row(saved, row)
    check(len(tails) == 148 and len(comparisons) == 2496, "A comparison census")
    check(decision(comparisons) == data["decision"], "A eligibility mismatch")
    return comparisons
