"""Independently replay registered clocks. No engine, private files or network needed."""

import argparse
import csv
from fractions import Fraction
from pathlib import Path
from statistics import median
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import a119
import b126
from common import check, load

FOCUS = {
    "A119": (
        "seek/o/0/actual",
        "seek/o/0",
        "mixed",
        "primary_grouped",
        "pressure",
        "query/rss",
        "build/rss",
        *a119.GUARDS,
    ),
    "B126": tuple(b126.GROUPS),
}
BOTH = ("overview", "pairs", "tails", "controls", "coverage", "clocks")
OPTIONS = {
    "A119": (*BOTH, "pressure", "processes", "costs"),
    "B126": (*BOTH, "setup", "physical", "support"),
}


def replay(version):
    data = load(version)
    comparisons = (a119 if version == "A119" else b126).replay(data)
    return data, comparisons


def summarize(version, metadata, comparison):
    a = version == "A119"
    ratios = comparison["ratios"]
    defined = None not in ratios
    if a:
        low, high = metadata["leave_min"], metadata["leave_max"]
        rate = metadata["gm"]
    else:
        leave = [median(ratios[:i] + ratios[i + 1 :]) for i in range(6)] if defined else []
        low, high = (min(leave), max(leave)) if leave else (None, None)
        rate = comparison["paired_median"]
    return dict(
        population=metadata["graph"] if a else metadata["case"],
        stratum="reader" if a else metadata["stratum"],
        arm=metadata["arm"],
        baseline=metadata["baseline"],
        metric=metadata["metric"],
        unit=metadata["unit"] if a else "ns",
        estimator="geometric" if a else "median",
        ratio=rate,
        leave_min=low,
        leave_max=high,
        worst=max(ratios) if defined else None,
        **{k: v for k, v in comparison.items() if k != "ratios"},
        **{f"paired_{i + 1}": r for i, r in enumerate(ratios)},
    )


def reversed_sign(x, y):
    return None if x is None or y is None else (x < 1 < y or y < 1 < x)


def controls(version, rows):
    arms = ("A118", "A117", "Auto") if version == "A119" else ("trial", "role", "flip")
    table = {(r["population"], r["metric"], r["baseline"]): r for r in rows if r["arm"] == arms[0]}
    for (population, metric, baseline), x in table.items():
        if baseline != arms[1]:
            continue
        y = table[population, metric, arms[2]]
        check(x["candidate_sum"] == y["candidate_sum"], "control drift")
        yield dict(
            population=population,
            stratum=x["stratum"],
            arm=arms[0],
            metric=metric,
            unit=x["unit"],
            estimator=x["estimator"],
            left=arms[1],
            left_ratio=x["ratio"],
            left_total=x["total_ratio"],
            left_delta=x["delta"],
            right=arms[2],
            right_ratio=y["ratio"],
            right_total=y["total_ratio"],
            right_delta=y["delta"],
            control_flip=reversed_sign(x["ratio"], y["ratio"]),
            cost_flip=reversed_sign(x["total_ratio"], y["total_ratio"]),
            left_weight_flip=reversed_sign(x["ratio"], x["total_ratio"]),
            right_weight_flip=reversed_sign(y["ratio"], y["total_ratio"]),
        )


def reader_view(data, view):
    if view == "processes":
        for p in data["processes"]:
            yield p
    elif view == "coverage":
        for graph, cells in data["coverage"].items():
            for key, (n, h, rows, *degrees) in cells.items():
                yield dict(
                    graph=graph,
                    cell=key,
                    requests=n,
                    hits=h,
                    misses=n - h,
                    returned=rows,
                    left_degree=degrees[0] if degrees else None,
                    right_degree=degrees[1] if degrees else None,
                )
    elif view == "costs":
        yield from data["costs"]
    else:
        for label, cell, n, reps, emitted, elapsed in data["batches"]:
            yield dict(
                label=label, cell=cell, requests=n, repetitions=reps, emitted=emitted, elapsed_ns=elapsed
            )


def body_view(data, view):
    for c in data["cases"]:
        preset = dict(population=c["name"], stratum=c["stratum"])
        meta = c["preflight"]
        if view == "setup":
            yield dict(
                **preset,
                target_edges=c["target_edges"],
                other_edges=c["other_edges"],
                target_source_bytes=c["sorted_source_bytes"][0],
                other_source_bytes=c["sorted_source_bytes"][1],
                extract_ns=meta["CASE"][0],
                oracle_ns=meta["CASE"][1],
                fixed_encode_ns=meta["COMPANION"][0],
                fixed_sync_ns=meta["COMPANION"][1],
                fixed_open_ns=meta["COMPANION"][2],
                preflight_ns=meta["PREFLIGHT"][0],
            )
        elif view == "physical":
            for arm in b126.ARMS:
                yield dict(
                    **preset,
                    arm=arm,
                    **meta[arm],
                    target_cap=c["target_cap"],
                    fixed=c["fixed_operand_bytes"],
                    fixed_capacity=c["fixed_capacity"],
                    total=c["combined_image_bytes"][arm],
                )
        elif view == "coverage":
            for k in b126.KERNELS:
                n, h, r = c["oracle"][k]
                yield dict(**preset, kernel=k, requests=n, positive=h, empty=n - h, returned=r)
        else:
            for b, seat, arm, stages, kernels in c["runs"]:
                order = list(zip(b126.BUILD, stages, strict=True))
                for phase, elapsed in order[:-1] + kernels + order[-1:]:
                    yield dict(
                        **preset, block=b, scored=b > 0, seat=seat, arm=arm, phase=phase, elapsed_ns=elapsed
                    )


def records(version, data, comparisons, view):
    check(view in OPTIONS[version], "view unavailable for this experiment")
    if view == "support":
        for case in data["cases"]:
            for row, pair in b126.support_groups(case):
                exposure = {k: row[k] for k in ("kernels", "calls_per_block", "positive_per_block")}
                if pair is None:
                    yield dict(
                        population=row["case"],
                        stratum=row["stratum"],
                        arm=row["arm"],
                        baseline=row["baseline"],
                        metric=row["metric"],
                        **exposure,
                    )
                else:
                    yield dict(**summarize(version, row, pair), **exposure)
        return
    if view in ("clocks", "coverage", "costs", "processes", "setup", "physical"):
        yield from (reader_view if version == "A119" else body_view)(data, view)
        return
    rows = [summarize(version, m, c) for m, c in comparisons]
    if view == "controls":
        yield from controls(version, rows)
        return
    for r in rows:
        metric = r["metric"]
        if view == "overview" and metric not in FOCUS[version]:
            continue
        if view == "tails":
            if version == "A119" and not metric.startswith("cell/"):
                continue
            if r["worst"] is None or r["worst"] <= 1.5:
                continue
        if view == "pressure":
            if not metric.startswith("cell/pressure_") or metric == "cell/pressure_warm":
                continue
            n, h, answer, left, right = data["coverage"][r["population"]][metric[5:]]
            r.update(left_degree=left, right_degree=right, answer=answer)
        yield r


def render(version, checked, view, out):
    rows = list(records(version, *checked, view))
    fields = list(dict.fromkeys(k for row in rows for k in row))
    writer = csv.DictWriter(out, fieldnames=fields, delimiter="\t", lineterminator="\n")
    writer.writeheader()
    for row in rows:
        writer.writerow(
            {k: format(float(v), ".15g") if isinstance(v, (float, Fraction)) else v for k, v in row.items()}
        )


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("experiment", choices=("verify", "A119", "B126"))
    cli.add_argument("--view", choices=sorted(set(OPTIONS["A119"] + OPTIONS["B126"])))
    args = cli.parse_args()
    if args.experiment == "verify":
        if args.view:
            cli.error("select A119 or B126 to render a view")
        a, ac = replay("A119")
        b, bc = replay("B126")
        print(
            "A119",
            len(a["processes"]),
            "processes",
            len(a["batches"]),
            "cells",
            len(ac),
            "contrasts",
            a["decision"]["decision"],
        )
        print(
            "B126",
            len(b["cases"]),
            "cases",
            sum(len(c["runs"]) for c in b["cases"]),
            "turns",
            len(bc),
            "contrasts, warm-up preserved and excluded",
        )
        return
    if args.view and args.view not in OPTIONS[args.experiment]:
        cli.error("unavailable view for " + args.experiment)
    render(args.experiment, replay(args.experiment), args.view or "overview", sys.stdout)


if __name__ == "__main__":
    main()
