"""Render the registered comparisons, diagnostic counts and a separate sensitivity analysis."""

import argparse
from fractions import Fraction
from itertools import product
from pathlib import Path
from statistics import median
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import sensitivity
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
        records = [calibrated[name, api, sweep, arm] for arm in "BDZ"]
        fields = ("faster_than_both", "slower_than_both", "between_or_tied")
        counts = [" / ".join(str(v[k]) for k in fields) for v in records]
        yield [name, label(api, sweep), ratio(records[0]["gm_s_over_t"]),
               ratio(records[0]["gm_weighted_spread"]), *counts]


def scoped(row):
    if row["cohort"] == "secondary":
        return "secondary" if row["subset"] == "overall" else ""
    return {"overall": "primary", "nonuniform_declined": "crossings",
            "nonuniform": "scatter"}.get(row["subset"], "")


def launch_rows(results):
    clocks = {}
    for row in results["blocks"]:
        name = scoped(row)
        if name:
            cell = name, row["api"], row["sweep"], row["pair"]
            x = clocks.setdefault(cell, [])
            replay.check(row["block"] == len(x), "reversal order")
            x.append(Fraction(row["candidate_ns"], row["control_ns"]))
    for v in results["ratios"]:
        name = scoped(v)
        if not name:
            continue
        splits = ("earlier", "later", "ids_first", "http_first", "forward", "reverse")
        values = clocks[name, v["api"], v["sweep"], v["pair"]]
        omitted = [replay.mean(values[:i] + values[i + 2:]) for i in range(0, 60, 2)]
        yield [name, label(v["api"], v["sweep"]), pair_name(v["pair"]),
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
        if scoped(v):
            durations = [f"{v[field + '_ns']/1e6:.4f}" for field in ("p50", "p95", "p99", "max")]
            yield [scoped(v), label(v["api"], v["sweep"]), v["arm"], v["n"],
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
        model = a.refs[key]["model"]
        records = {}
        for arm in replay.ARMS:
            observed = [a.observed[api, s, arm, key] for api, s in replay.CELLS]
            replay.check(all(r == observed[0] for r in observed), "counter dispersion", key, arm)
            records[arm] = observed[0]
        packed = records["T"]["packed"]
        replay.check(records["T"] == records["S"], "sham difference", key)
        _, runs, _, _, _, passes = packed.split(",")
        replay.check(runs == g["pushes"], "packed runs", key)
        z = "recovered" if records["Z"]["packed"] else "direct"
        if records["B"]["packed"]:
            band, bins, pending = "recovered", "n/a", "n/a"
        else:
            band = " / ".join(records["B"]["group"].split(",")[-2:])
            bins = records["D"]["group"].split(",")[-1]
            pending = f"{model['queued']} / {model['peak_live']}"
        yield [key, g["candidates"], g["inner"], g["matches"], g["weighted"], g["rows"],
               f"{runs} / {passes}", z, band, bins, pending]


def loss_count(v):
    return f"{v['slower']} + {v['ties']}t" if v["ties"] else v["slower"]


def balance_rows(results):
    for v in sensitivity.measure(results):
        yield [scoped(v | {"cohort": "primary"}), label(v["api"], v["sweep"]), v["arm"],
               *[ratio(v[k]) for k in ("over_t", "over_s", "low", "high")]]


def paired_rows(results):
    for v in sensitivity.primary_sensitivity(results):
        yield [label(v["api"], v["sweep"]), pair_name(v["pair"]),
               *[v[k] for k in ("faster", "slower", "tied", "below", "above", "inside")]]


def build(a, results):
    parts = ["# Ordering tied prefixes · complete results"]
    add = parts.append
    pairs = [pair_name(k) for k in replay.PAIRS]
    add("See the [measurement rules](METHOD.md) and [interpretation](README.md). All twelve "
        "queries are reused. Crossings means the two nonuniform declines, stridelate and "
        "fringelate. Scatter means those two plus strideok and fringeok. These nested sets "
        "use the same clocks as the corresponding primary cohort rows. The secondary "
        "cohort is separate. Only process measurements cover both cohorts and passes.")
    add("## Observed diagnostic work")
    add("Counters agree across APIs and diagnostic passes. Hits count matched endpoint pairs. "
        "Uniform counts those with constant complete order words on each side. T and S show "
        "packed runs / distribution passes. Packed runs equaled weighted pushes on this panel. "
        "Z either emitted directly or recovered by packing. B and D show final runs / mixed "
        "groups. For D, zero bins means comparison sorting. A blank diagnostic bin count on "
        "capacity recovery is shown as n/a. The final column contains independent model "
        "predictions of queued positions / peak live records. Timed calls had no traces.")
    add(grid(["Query", "Candidates", "Inner", "Hits", "Uniform", "Rows", "T and S", "Z",
              "B and D", "D bins", "Model queue"], work(a)))
    add("The packed run and band run columns measure different stages. The latter allow "
        "coalescing projected values once relative order is fixed. Both strategies still expand "
        "all logical row occurrences. A head-to-head comparison of these counters alone "
        "cannot establish a speedup.")
    add("## All registered contrasts")
    add("Lower than one favors the numerator. Overall covers all six requests in the named "
        "cohort. Legal and declined refer to Z eligibility. The four nonuniform requests and "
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
        add("### " + cohort.title() + " calibration against both weighted processes")
        add("Each triple counts faster than both / slower than both / between or tied. "
            "The three counts sum to 60. Spread is the geometric mean of max(S/T, T/S) "
            "within a block. This describes control variation and supplies no decision threshold.")
        add(grid(["Set or query", "API", "S/T", "Spread", "B", "D", "Z"], control_rows(results, cohort)))
    add("## Order sensitivity")
    add("Earlier and Later compare the numerator launching "
        "before or after its denominator. Rust leads and HTTP leads split by API execution order. "
        "Forward and Reversed refer to the first and second block of each matched reversal pair. "
        "Each split has 30 blocks. Slower counts pairs whose geometric mean exceeds one. "
        "Omit min and max give an additional sensitivity check over all 30 choices of a single "
        "pair to remove. The export includes every position and mirror for all sets and queries.")
    add(grid(["Set", "API", "Pair", "Earlier", "Later", "Rust leads", "HTTP leads",
              "Forward", "Reversed", "Slower /30", "Omit min", "Omit max"], launch_rows(results)))
    add("## Legal and crossing interactions")
    add("For each block divide the legal time ratio by its crossing partner's ratio. Take the "
        "geometric mean of those quotients. Matched uses block totals for the two primary or "
        "three secondary profile pairs. The singleton and capacity controls have no crossing "
        "partners. The two members of a pair can also differ in ordering work.")
    add(grid(["Cohort", "Profile", "API", *pairs], interactions(results)))
    add("## Latency and serial throughput")
    add("Nearest-rank quantiles use 120 calls for crossings, 240 for scatter and 360 per full "
        "cohort in each arm and API pass. Durations are milliseconds. QPS divides the number of "
        "calls by total query seconds. The export includes every individual request and subset.")
    add(grid(["Set", "API", "Arm", "Calls", "p50", "p95", "p99", "Max", "QPS"],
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
    add("## Paired sham sensitivity")
    add("These additional calculations use all observed clocks. They do not change the registered "
        "estimates. First compare each primary ratio within one reversal pair against one and "
        "against the range between S/T and T/S in the same two blocks. Faster, slower and tied "
        "compare with one. Below, above and inside compare with that sham range, including "
        "its endpoints in the last count.")
    add(grid(["API", "Pair", "Faster", "Slower", "Tied", "Below", "Above", "Inside"],
             paired_rows(results)))
    add("Next keep the numerator fixed and replace the weighted denominator by a mixture of "
        "15 T and 15 S pairs. Low and high give the extremes over all 1,180,980 assignments "
        "with the stated [balance constraints](METHOD.md#paired-sham-sensitivity). Each pair "
        "uses the same denominator in both orders. The first two columns of estimates show "
        "the original comparisons using T alone and S alone. No sampling inference follows.")
    add(grid(["Set", "API", "Arm", "Over T", "Over S", "Low", "High"], balance_rows(results)))
    return "\n\n".join(parts) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--source", type=Path, default=replay.SOURCE)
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
