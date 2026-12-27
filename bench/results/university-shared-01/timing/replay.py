"""Recompute the fixed screen from public, integer-valued observations."""

import argparse
import csv
from fractions import Fraction as F
import json
from pathlib import Path
import runpy
import sys

HERE = Path(__file__).resolve().parent
R = runpy.run_path(str(HERE / "records.py"))
check = R["require"]
ARMS = R["LAYOUTS"]
BLOCKS = R["BLOCKS"]
N = R["N"]
PERF = F(95, 100)
SAFETY = F(110, 100)
CELL = F(150, 100)


def median(values):
    series = sorted(values)
    n = len(series)
    check(n > 0, "empty median")
    return (F(series[(n - 1) // 2]) + F(series[n // 2])) / 2


def nearest(values):
    """A nearest-rank statistic uses observed values, including zeros."""
    data = sorted(values)
    n = len(data)
    check(n and data[0] >= 0, "invalid sample")
    percentiles = {f"p{p}": data[(p * n - 1) // 100] for p in (50, 95, 99)}
    return dict(n=n, zero=data.count(0), sum=sum(data), max=data[-1], **percentiles)


def rounded(x):
    if x is None:
        return None
    x = F(x)
    return x.numerator if x.denominator == 1 else round(float(x), 8)


def paired(x, y, limit, minimum=0):
    check(len(x) == len(y) == 8, "incomplete matched blocks")
    check(min(x + y) >= 0, "negative measurement")
    values = [F(u, v) for u, v in zip(x, y) if u and v]
    wins = sum(u < v for u, v in zip(x, y))
    ratio = median(values) if len(values) == 8 else None
    if limit is None:
        verdict = "descriptive"
    else:
        valid = ratio is not None and ratio <= limit and wins >= minimum
        verdict = "pass" if valid else "hold"
    return dict(
        candidate=x,
        reference=y,
        wins=wins,
        ratio=ratio,
        pairs=len(values),
        limit=limit,
        verdict=verdict,
    )


def statistics(clocks, groups):
    """Separate first calls, three warm calls and whole-sweep clocks."""
    tails = {}
    for layout, rows in clocks.items():
        for b in BLOCKS:
            first = [r[4 * b] for r in rows]
            warm = [r[4 * b + 1 : 4 * b + 4] for r in rows]
            for name, ids in groups.items():
                tails[layout, b, "first", name] = nearest(first[i] for i in ids)
                tails[layout, b, "warm", name] = nearest(x for i in ids for x in warm[i])
    return tails


def criteria(processes, tails, groups):
    """Each yielded test pairs two vectors, with one observation per block."""
    direct = {
        "batch": "batch",
        "open": "open",
        "query_peak": "query_peak_rss",
        "validation_peak": "memory_peak_rss",
        "live_rss": "rss_live",
    }
    for name, field in direct.items():
        vectors = {a: [processes[a, b][field] for b in BLOCKS] for a in ARMS}
        yield name, vectors, 4 * N if name == "batch" else 1, PERF if name == "batch" else SAFETY
    for phase, count in (("first", N), ("warm", 3 * N)):
        vectors = {a: [tails[a, b, phase, "all"]["p99"] for b in BLOCKS] for a in ARMS}
        yield phase + "_p99", vectors, count, SAFETY
    for name, ids in groups.items():
        stats = ["sum", "p99"] if name.startswith(("op/", "order/")) else ["sum"]
        for stat in stats:
            vectors = {a: [tails[a, b, "warm", name][stat] for b in BLOCKS] for a in ARMS}
            key = name if stat == "sum" else "tail/" + name
            yield key, vectors, 3 * len(ids), None if name == "all" else CELL


def compare(processes, tails, groups):
    comparisons = {}
    for key, values, count, limit in criteria(processes, tails, groups):
        for arm in ARMS[1:]:
            test = paired(values["shared"], values[arm], limit, 6 if key == "batch" else 0)
            comparisons[arm, key] = dict(test, per_block=count)
    check(len(comparisons) == 777, "unexpected set of comparisons")
    return comparisons


def independent_clocks(directory, layouts):
    storage, counts, terms = R["catalog"](layouts)
    cases, groups, identities, observed = R["workload"](directory, counts, terms)
    preflight = R["preflight"](directory)
    paths = R["intersections"](directory, cases, preflight)
    procs = R["processes"](directory, storage)
    clocks = {a: R["samples"](directory, a, procs) for a in ARMS}
    tails = statistics(clocks, groups)
    tests = compare(procs, tails, groups)
    return dict(
        storage=storage,
        cases=cases,
        groups=groups,
        identities=identities,
        preflight=preflight,
        paths=paths,
        observed=observed,
        procs=procs,
        clocks=clocks,
        tails=tails,
        tests=tests,
    )


def process_summary(arm, study):
    blocks = [study["procs"][arm, b] for b in BLOCKS]
    wire, retained, combined = study["storage"][arm]
    data = dict(
        index_bytes=wire,
        retained_bytes=retained,
        combined_bytes=combined,
        index_bytes_per_triple=rounded(F(wire, R["ROWS"])),
        combined_bytes_per_triple=rounded(F(combined, R["ROWS"])),
    )
    for field in (
        "read_ns",
        "validate_ns",
        "drop_ns",
        "open",
        "batch",
        "query_wall_ns",
        "query_peak_rss",
        "memory_peak_rss",
        "rss_base",
        "rss_raw",
        "rss_both",
        "rss_live",
    ):
        key = field + "_ns" if field in ("open", "batch") else field
        data[key] = rounded(median(b[field] for b in blocks))
    data["calls_per_second"] = rounded(median(F(4 * N * 10**9, b["batch"]) for b in blocks))
    for phase in ("first", "warm"):
        stats = [study["tails"][arm, b, phase, "all"] for b in BLOCKS]
        data[phase] = {
            k + "_ns": rounded(median(row[k] for row in stats)) for k in ("p50", "p95", "p99")
        }
        data[phase].update(
            zeros=sum(row["zero"] for row in stats), calls=sum(row["n"] for row in stats)
        )
    return data


def exclusion_range(test):
    ratios = [F(x, y) for x, y in zip(test["candidate"], test["reference"]) if x and y]
    if len(ratios) < 8:
        return None
    values = [median(ratios[:b] + ratios[b + 1 :]) for b in BLOCKS]
    return [rounded(min(values)), rounded(max(values))]


def hold(study, arm, key):
    row = study["tests"][arm, key]
    return dict(
        control=arm,
        metric=key,
        per_block=row["per_block"],
        candidate=row["candidate"],
        reference=row["reference"],
        wins=row["wins"],
        ratio=rounded(row["ratio"]),
        limit=rounded(row["limit"]),
        omit_one_block=exclusion_range(row),
    )


def equal_weight(groups, clocks, arm):
    """Give each effective operation one vote, averaged over its repeated slots."""
    multipliers = {}
    for ids in groups:
        multipliers.setdefault(len(ids), []).extend(ids)
    result = []
    for layout in ("shared", arm):
        warm = clocks[layout]
        series = []
        for b in BLOCKS:
            total = sum(
                F(sum(sum(warm[i][4 * b + 1 : 4 * b + 4]) for i in ids), n)
                for n, ids in multipliers.items()
            )
            series.append(total)
        result.append(series)
    return rounded(paired(*result, None)["ratio"])


def sensitivity(arm, study):
    """Secondary diagnostics only. These never revise a primary outcome."""
    controls = {key: t for (a, key), t in study["tests"].items() if a == arm}
    counterexamples = {}
    unique = set()
    members = set()
    for metric, test in controls.items():
        if test["limit"] is None or test["ratio"] is None:
            continue
        unpaired = median(test["candidate"]) / median(test["reference"])
        if (unpaired <= test["limit"]) != (test["ratio"] <= test["limit"]):
            counterexamples[metric] = dict(
                ratio_of_medians=rounded(unpaired), median_paired_ratio=rounded(test["ratio"])
            )
        if test["verdict"] == "hold" and test["limit"] == CELL:
            ids = study["groups"][metric.removeprefix("tail/")]
            unique.add((metric.startswith("tail/"), tuple(ids)))
            members.update(ids)
    omit = {}
    for operation in R["OPS"]:
        removed = controls["op/" + operation]
        series = []
        for field in ("candidate", "reference"):
            series.append([u - v for u, v in zip(controls["all"][field], removed[field])])
        omit[operation] = rounded(paired(*series, None)["ratio"])
    cells = [x for x in controls.values() if x["limit"] == CELL]
    weights = {k: equal_weight(ids, study["clocks"], arm) for k, ids in study["identities"].items()}
    return dict(
        ratio_method_disagreements=counterexamples,
        equal_weight_warm_ratios=weights,
        distinct_failing_cell_tests=len(unique),
        request_ids_in_failing_cells=len(members),
        warm_sum_omitting_operation=omit,
        failing_cells_by_limit={
            str(v / 100): sum(t["ratio"] is None or t["ratio"] > F(v, 100) for t in cells)
            for v in (125, 150, 175, 200)
        },
    )


def report(study):
    tests = study["tests"]
    holds = [hold(study, a, k) for (a, k), t in sorted(tests.items()) if t["verdict"] == "hold"]

    def outcome(arms):
        return "HOLD" if any(row["control"] in arms for row in holds) else "STUDY"

    batches = [p["checked_answers"] for p in study["procs"].values()]
    n_gates = sum(t["limit"] is not None for t in tests.values())
    summary = dict(
        primary=outcome(("standalone", "pages")),
        incremental=outcome(("grouped",)),
        distinct_triples=R["ROWS"],
        request_slots=len(study["cases"]),
        blocks=len(BLOCKS),
        effective_calls={k: len(v) for k, v in study["identities"].items()},
        query_processes=len(batches),
        memory_processes=len(batches),
        preflight_answers=sum(x["verified"] for x in study["preflight"].values()),
        visible_distinct_triples=study["observed"],
        checked_answers=sum(batches),
        first_and_warm_calls=len(batches) * 4 * N,
        whole_sweep_calls=len(batches) * 4 * N,
        strata=len(study["groups"]),
        gates=n_gates,
        descriptive=len(tests) - n_gates,
        failures={a: sum(x["control"] == a for x in holds) for a in ARMS[1:]},
    )
    common = (
        "batch",
        "open",
        "query_peak",
        "validation_peak",
        "live_rss",
        "first_p99",
        "warm_p99",
        "all",
    )
    return dict(
        summary=summary,
        medians={a: process_summary(a, study) for a in ARMS},
        paired_ratios={a: {k: rounded(tests[a, k]["ratio"]) for k in common} for a in ARMS[1:]},
        pages_by_order={
            order: {
                op: rounded(tests["pages", f"order/{op}/{order}"]["ratio"])
                for op in ("seek", "scan", "prefix0", "prefix1", "prefix2", "prefix3")
            }
            for order in R["ORDERS"]
        },
        holds=holds,
        sensitivity={a: sensitivity(a, study) for a in ARMS[1:]},
    )


def export(kind, study):
    w = csv.writer(sys.stdout, lineterminator="\n")
    if kind == "comparisons":
        w.writerow(
            ["control", "metric", "per_block", "pairs", "wins", "ratio", "limit", "verdict"]
            + [f"{a}_{b}" for a in ("shared", "control") for b in BLOCKS]
        )
        for (a, name), x in sorted(study["tests"].items()):
            w.writerow(
                [
                    a,
                    name,
                    x["per_block"],
                    x["pairs"],
                    x["wins"],
                    rounded(x["ratio"]),
                    rounded(x["limit"]),
                    x["verdict"],
                    *x["candidate"],
                    *x["reference"],
                ]
            )
    elif kind == "tails":
        w.writerow(
            [
                "layout",
                "block",
                "phase",
                "stratum",
                "n",
                "zero",
                "sum_ns",
                "max_ns",
                "p50_ns",
                "p95_ns",
                "p99_ns",
            ]
        )
        for index, s in sorted(study["tails"].items()):
            w.writerow([*index, *(s[k] for k in ("n", "zero", "sum", "max", "p50", "p95", "p99"))])
    elif kind == "requests":
        w.writerow(
            ["id", "operation", "order", "family", "presence", "warm_per_layout"]
            + [a + "_ns" for a in ARMS]
        )
        for k, c in enumerate(study["cases"]):
            totals = [sum(t for j, t in enumerate(study["clocks"][a][k]) if j % 4) for a in ARMS]
            w.writerow([k, *c, 3 * len(BLOCKS), *totals])
    else:
        raise ValueError("unknown table")


def main(layouts, table):
    study = independent_clocks(HERE, layouts)
    result = report(study)
    check(json.loads((HERE / "results.json").read_text()) == result, "published results changed")
    if table:
        export(table, study)
        return
    summary = result["summary"]
    print("Primary", summary["primary"], "· incremental", summary["incremental"])
    print(summary["checked_answers"], "verified calls across", summary["blocks"], "blocks")
    print("Control       batch time ratio    failed gates")
    for a in ARMS[1:]:
        print(f"{a:<15}{result['paired_ratios'][a]['batch']:>9.6f}{summary['failures'][a]:>13}")
    print("Published timing, process and storage summaries agree.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--layouts", type=Path, default=HERE.parent)
    parser.add_argument("--table", choices=("comparisons", "tails", "requests"))
    args = parser.parse_args()
    main(args.layouts, args.table)
