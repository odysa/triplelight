"""Render the registered comparisons, diagnostic counts and a separate sensitivity analysis."""

import argparse
from fractions import Fraction
from itertools import product
from pathlib import Path
from statistics import median
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import headroom
import replay


def grid(headers, rows):
    lines = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    for row in rows:
        replay.check(len(row) == len(headers), "presentation width", row)
        lines.append("| " + " | ".join(map(str, row)) + " |")
    return "\n".join(lines)


def label(api, sweep=None):
    name = "HTTP" if api == "http" else "Rust"
    return name if sweep is None else name + (" repeat" if sweep else " first")


def ratio(value):
    return f"{value:.6f}"


def pair_name(pair):
    return "/".join(pair)


def scopes(cohort):
    groups = replay.GROUPS[cohort]
    return list(sorted(groups, key=lambda name: name != "overall")) + list(groups["overall"])


def matrix(results, cohort):
    stats = {}
    for row in results["ratios"] + results["keys"]:
        if row["cohort"] == cohort:
            name = row.get("key", row["subset"])
            stats[name, row["api"], row["sweep"], row["pair"]] = row
    for name, (api, sweep) in product(scopes(cohort), replay.CELLS):
        yield name, api, sweep, [stats[name, api, sweep, pair] for pair in replay.PAIRS]


def control_rows(results, cohort):
    calibrated = {}
    for row in results["calibration"]:
        if row["cohort"] == cohort:
            name = row["key"] or row["subset"]
            calibrated[name, row["api"], row["sweep"], row["arm"]] = row
    for name, (api, sweep) in product(scopes(cohort), replay.CELLS):
        records = [calibrated[name, api, sweep, arm] for arm in "TXZ"]
        fields = ("faster_than_both", "slower_than_both", "between_or_tied")
        counts = [" / ".join(str(v[k]) for k in fields) for v in records]
        yield [name, label(api, sweep), ratio(records[0]["gm_s_over_f"]),
               ratio(records[0]["gm_packed_spread"]), *counts]


def launch_rows(results):
    # Every deletion removes both opposite orders. Preserve all original estimates.
    clocks = {}
    fields = ("api", "sweep", "cohort", "pair")
    for row in results["blocks"]:
        if row["subset"] == "overall":
            cell = tuple(row[f] for f in fields)
            x = clocks.setdefault(cell, [])
            replay.check(row["block"] == len(x), "reversal order")
            x.append(Fraction(row["candidate_ns"], row["control_ns"]))
    for v in results["ratios"]:
        if v["subset"] != "overall" or v["pair"] not in ("TF", "ZT", "ZX", "SF", "TS", "ZF", "ZS"):
            continue
        splits = ("earlier", "later", "ids_first", "http_first", "forward", "reverse")
        values = clocks[tuple(v[f] for f in fields)]
        omitted = [replay.mean(values[:i] + values[i + 2:]) for i in range(0, 60, 2)]
        yield [v["cohort"], label(v["api"], v["sweep"]), pair_name(v["pair"]),
               *[ratio(v["gm_" + k]) for k in splits], v["mirror_slower"],
               ratio(min(omitted)), ratio(max(omitted))]


def interactions(results):
    rows = {}
    for v in results["interaction"]:
        k = v["cohort"], v["profile"], v["api"], v["sweep"]
        rows.setdefault(k, {})[v["pair"]] = v["gm"]
    for (cohort, name, api, sweep), values in sorted(rows.items()):
        yield [cohort, name, label(api, sweep), *[ratio(values[p]) for p in replay.PAIRS]]


def distribution_rows(results):
    for v in results["latency"]:
        if v["subset"] == "overall":
            durations = [f"{v[field + '_ns']/1e6:.4f}" for field in ("p50", "p95", "p99", "max")]
            yield [v["cohort"], label(v["api"], v["sweep"]), v["arm"], v["n"],
                   *durations, f"{v['serial_qps']:.1f}"]


def process_rows(a):
    for api, arm in product(replay.APIS, replay.ARMS):
        rows = [r for (interface, _, m), r in a.sessions.items() if interface == api and m == arm]
        def field(name):
            return [int(r[name]) for r in rows]
        n = sum(field("calls"))
        wall = field("wall_ns")
        peak = field("peak_bytes")
        throughput = n * 1e9 / sum(wall)
        drop = f"{sum(field('drop_ns'))/1e6:.3f}" if api == "ids" else "n/a"
        yield [label(api), arm, n, f"{median(wall)/1e6:.2f}", f"{throughput:.1f}",
               f"{median(peak)/2**20:.2f}", f"{max(peak)/2**20:.2f}", drop]


def process_effects(rows):
    for r in rows:
        yield [label(r["api"]), pair_name(r["pair"]), ratio(r["gm_peak_bytes"]),
               r["higher_peak_bytes"], ratio(r["gm_wall_ns"]), r["higher_wall_ns"],
               ratio(r["gm_query_ns"]), r["higher_query_ns"]]


def work(a):
    for key in replay.CASES:
        g = a.geometry[key]
        records = {}
        for arm in replay.ARMS:
            observed = [a.observed[api, s, arm, key] for api, s in replay.CELLS]
            combinations = {(r["packed"], r["group"]) for r in observed}
            replay.check(len(combinations) == 1, "counter dispersion", key, arm)
            records[arm] = combinations.pop()
        packed = records["F"][0]
        replay.check(packed == records["S"][0] == records["T"][0], "packed difference", key)
        replay.check(packed.split(",")[1] == g["pushes"], "observed run count")
        _, runs, _, _, _, passes = packed.split(",")
        if records["X"][0]:
            replay.check(records["Z"][0] == packed, "recovery counter difference")
            _, x_runs, _, _, _, x_passes = records["X"][0].split(",")
            action = f"replay {x_runs} / {x_passes}"
            recovered = "packed"
        else:
            action = f"direct {g['runs']}"
            recovered = "direct"
        yield [key, g["candidates"], g["inner"], g["matches"], g["weighted"], g["rows"],
               g["pushes"], f"{runs} / {passes}", action, recovered]


def loss_count(v):
    return f"{v['slower']} + {v['ties']}t" if v["ties"] else v["slower"]


def bound_rows(a):
    for v in headroom.search(a)["summary"]:
        names = v["z_cases"].replace(",", ", ")
        yield [v["cohort"], label(v["api"], v["sweep"]), v["rule"], v["choices"], names,
               *[ratio(v[k]) for k in ("over_f", "over_s", "omitted_f", "omitted_s")], v["agreement"]]


def build(a, results):
    parts = ["# Weighted ordering and guarded recovery · complete results"]
    add = parts.append
    pairs = [pair_name(k) for k in replay.PAIRS]
    add("See the [measurement rules](METHOD.md) and [interpretation](README.md). The first six "
        "queries form the primary cohort. The next six repeat prior requests on the new store. "
        "Each cohort, API and pass has its own estimates. Only process measurements cover both "
        "passes and both cohorts.")
    add("## Observed diagnostic work")
    add("Counters agree across APIs and diagnostic passes. Candidates count possible witness "
        "products. Hits count matched endpoint pairs. Uniform counts hits with constant complete "
        "order words on each side. F and S push one record per logical row. T pushes one per "
        "uniform hit and the full product otherwise. The F, S and T packed column reports the "
        "measured run count and distribution passes. X reports direct emission positions or "
        "the ordinary replay run count and passes. Z either emitted directly with the X counters "
        "or packed with the T counters. Timed processes had no traces.")
    add(grid(["Query", "Candidates", "Inner", "Hits", "Uniform", "Rows", "T pushes",
              "F, S, T packed", "X", "Z"], work(a)))
    add("On this snapshot the F, S and T packed run counts all equal the weighted push count. "
        "The original packer already coalesces adjacent identical keys. A reduction in pushes "
        "leaves distribution and logical row expansion to do.")
    add("## All registered contrasts")
    add("Lower than one favors the numerator. Overall covers all six requests in the named "
        "cohort. Legal and declined refer to X eligibility. The four nonuniform requests and "
        "their legal and declined halves overlap the other primary sets. Each value is the "
        "geometric mean of 60 matched ratios of total query clocks within a block. Each "
        "individual request uses the same calculation on that request alone.")
    for cohort in replay.GROUPS:
        data = list(matrix(results, cohort))
        add("### " + cohort.title() + " timing ratios")
        add(grid(["Set or query", "API", *pairs],
                 ([name, label(api, s), *[ratio(r["gm"]) for r in row]] for name, api, s, row in data)))
        add("### " + cohort.title() + " losses out of 60 blocks")
        add("Counts use strict comparisons on integer durations. A suffix such as + 1t "
            "denotes one additional exact tie. The export retains both clocks and positions "
            "for each individual loss and group loss.")
        add(grid(["Set or query", "API", *pairs],
                 ([name, label(api, s), *map(loss_count, row)] for name, api, s, row in data)))
        add("### " + cohort.title() + " calibration against both packed processes")
        add("Each triple counts faster than both / slower than both / between or tied. "
            "The three counts sum to 60. Spread is the geometric mean of max(S/F, F/S) "
            "within a block. This describes control variation and supplies no decision threshold.")
        add(grid(["Set or query", "API", "S/F", "Spread", "T", "X", "Z"], control_rows(results, cohort)))
    add("## Order sensitivity")
    add("These are six-request totals. Earlier and Later compare the numerator launching "
        "before or after its denominator. Rust leads and HTTP leads split by API execution order. "
        "Forward and Reversed refer to the first and second block of each matched reversal pair. "
        "Each split has 30 blocks. Slower counts pairs whose geometric mean exceeds one. "
        "Omit min and max give an additional sensitivity check over all 30 choices of a single "
        "pair to remove. The export includes every position and mirror for all sets and queries.")
    add(grid(["Cohort", "API", "Pair", "Earlier", "Later", "Rust leads", "HTTP leads",
              "Forward", "Reversed", "Slower /30", "Omit min", "Omit max"], launch_rows(results)))
    add("## Legal and crossing interactions")
    add("For each block divide the legal time ratio by its crossing partner's ratio. Take the "
        "geometric mean of those quotients. Matched uses block totals for the two primary or "
        "three secondary profile pairs. The singleton and capacity controls have no crossing "
        "partners. The two members of a pair can also differ in ordering work.")
    add(grid(["Cohort", "Profile", "API", *pairs], interactions(results)))
    add("## Latency and serial throughput")
    add("Nearest-rank quantiles over the six requests in each cohort use 360 calls per arm "
        "and API pass. The four duration columns are milliseconds. QPS divides the number of "
        "calls by total query seconds. The export includes every individual request and subset.")
    add(grid(["Cohort", "API", "Arm", "Calls", "p50", "p95", "p99", "Max", "QPS"],
             distribution_rows(results)))
    add("## Whole-process time and memory")
    add("Every row covers 60 processes with 24 calls each. Wall and peak RSS report medians "
        "of process observations. Max peak is the largest process peak. Wall QPS divides calls "
        "by summed process seconds. Drop sums the separate native result destruction clocks.")
    add(grid(["API", "Arm", "Calls", "Wall ms", "Wall QPS", "Peak MiB", "Max peak MiB", "Drop ms"],
             process_rows(a)))
    add("Ratios divide matched process measurements and take the geometric mean over 60 "
        "blocks. Higher counts blocks in which the numerator exceeded the denominator. Query "
        "sums all 24 query clocks per process. The process-level measures include both cohorts.")
    add(grid(["API", "Pair", "Peak RSS", "Higher /60", "Wall", "Higher /60", "Query", "Higher /60"],
             process_effects(results["worker_ratios"])))
    add("## Exploratory fixed-choice bounds")
    add("This post hoc calculation holds the measured clocks fixed and allows one T or Z choice "
        "per case across 60 blocks. Counts requires equal choices for cases with matching "
        "work counts. Case permits all 64 assignments. The minimum product of block totals "
        "gives the most favorable possible ratio under each rule. Both packed denominators "
        "remain fixed. The Z column lists cases assigned to Z by that minimum. All others use T.")
    add("Test/F and Test/S evaluate each mirror pair using a choice selected on the other 29 "
        "pairs, divided by F and S respectively. Same counts how often the reduced assignment "
        "agreed with the full-data minimum. The procedure changes no registered result. "
        "It measures neither dispatch cost nor generalization to unseen cases.")
    add(grid(["Cohort", "API", "Rule", "Choices", "Z", "Over F", "Over S",
              "Test/F", "Test/S", "Same /30"], bound_rows(a)))
    return "\n\n".join(parts) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--source", type=Path, default=ROOT / "source")
    parser.add_argument("--check", action="store_true", help="Compare with the release tables.")
    args = parser.parse_args()
    text = build(*replay.run(args.source))
    if args.check:
        replay.check((ROOT / "TABLES.md").read_text(encoding="utf-8") == text, "display table drift")
        print("All display tables match.")
    else:
        print(text, end="")


if __name__ == "__main__":
    main()
