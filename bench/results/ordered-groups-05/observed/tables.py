"""Generate the human-readable results from verified measurements."""

import argparse
from fractions import Fraction
from itertools import product
from pathlib import Path
from statistics import median
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import replay


def grid(headers, rows):
    lines = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    for row in rows:
        replay.check(len(row) == len(headers), "presentation width", row)
        lines.append("| " + " | ".join(map(str, row)) + " |")
    return "\n".join(lines)


def label(api, sweep=None):
    text = "HTTP" if api == "http" else "Rust"
    return text if sweep is None else text + (" repeat" if sweep else " first")


def ratio(value):
    return f"{value:.6f}"


def pair_name(pair):
    return "/".join(pair)


def matrix(rows, field, groups):
    by = {(r["api"], r["sweep"], r[field], r["pair"]): r for r in rows}
    for group, (api, sweep) in product(groups, replay.CELLS):
        cells = [by[api, sweep, group, pair] for pair in replay.PAIRS]
        yield [group, label(api, sweep), *[ratio(v["gm"]) for v in cells],
               ", ".join(str(v["slower"]) for v in cells)]


def sensitivity(rows):
    for v in rows:
        if v["subset"] == "overall" or v["pair"] not in replay.PAIRS[:4]:
            continue
        stats = [ratio(v["gm_" + name]) for name in
                 ("earlier", "later", "ids_first", "http_first", "forward", "reverse")]
        yield [label(v["api"], v["sweep"]), v["subset"], pair_name(v["pair"]),
               *stats, v["mirror_slower"]]


def order_changes(rows):
    for v in rows:
        before, after = v["gm_earlier"], v["gm_later"]
        if min(before, after) < 1 < max(before, after):
            yield [label(v["api"], v["sweep"]), v["key"], pair_name(v["pair"]),
                   ratio(v["gm"]), ratio(before), ratio(after)]


def interaction(rows):
    groups = {k: [] for k in replay.CELLS}
    for v in rows:
        groups[v["api"], v["sweep"]].append(v)
    for cell, records in groups.items():
        for profile in ("overall", "ridge", "fold", "dense"):
            values = [v for v in records if v["profile"] == profile]
            yield [label(*cell), "trios" if profile == "overall" else profile,
                   *[ratio(v["gm"]) for v in values]]


def process_rows(a):
    for api, arm in product(replay.APIS, replay.ARMS):
        sessions = [r for (interface, _, m), r in a.sessions.items() if interface == api and m == arm]
        def field(name):
            return [int(r[name]) for r in sessions]
        n = sum(field("calls"))
        wall = field("wall_ns")
        peak = field("peak_bytes")
        serial = n * 1e9 / sum(field("query_ns"))
        throughput = n * 1e9 / sum(wall)
        drop = f"{sum(field('drop_ns'))/1e6:.3f}" if api == "ids" else "n/a"
        yield [label(api), arm, n, f"{median(wall)/1e6:.2f}", f"{serial:.1f}", f"{throughput:.1f}",
               f"{median(peak)/2**20:.2f}", f"{max(peak)/2**20:.2f}", drop]


def rates(rows):
    for v in rows:
        msec = [f"{v[k + '_ns']/1e6:.4f}" for k in ("p50", "p95", "p99", "max")]
        yield [label(v["api"], v["sweep"]), v["subset"], v["arm"], v["n"], *msec,
               f"{v['serial_qps']:.1f}"]


def process_effects(rows):
    for r in rows:
        yield [label(r["api"]), pair_name(r["pair"]), ratio(r["gm_peak_bytes"]),
               r["higher_peak_bytes"], ratio(r["gm_wall_ns"]), r["higher_wall_ns"],
               ratio(r["gm_query_ns"]), r["higher_query_ns"]]


def work(a):
    for case in replay.CASES:
        g = a.geometry[case]
        counters = {}
        for arm in "FVXS":
            events = [a.observed[api, sweep, arm, case] for api, sweep in replay.CELLS]
            unique = {(m["route"], m["packed"], m["group"]) for m in events}
            replay.check(len(unique) == 1, "counter dispersion", arm, case)
            route, packed, group = unique.pop()
            if route == "observed":
                inner, runs, mixed = group.split(",")[3:]
                counters[arm] = f"direct {inner} / {runs} / {mixed}"
            else:
                fields = packed.split(",")
                counters[arm] = f"{fields[1]} / {fields[5]}"
        replay.check(counters["V"] == counters["S"], "control drift")
        yield [case, g["candidates"], g["matches"], g["rows"], g["unique_keys"],
               counters["F"], counters["V"], counters["X"]]


def budget(rows, api, sweep):
    """Descriptive equal-profile mixture arithmetic on observed total query clocks."""
    totals = {}
    for subset in ("legal", "late"):
        selected = [r for r in rows if (r["api"], r["sweep"], r["subset"], r["pair"])
                    == (api, sweep, subset, "XF")]
        replay.check(len(selected) == 24, "mixture input")
        totals[subset] = sum(r["candidate_ns"] - r["control_ns"] for r in selected)
    gain, loss = -totals["legal"], totals["late"]
    replay.check(loss > 0, "unexpected late direction")
    q = Fraction(gain, gain + loss) if gain > 0 else None
    return gain, loss, q


def mixtures(rows):
    for api, sweep in replay.CELLS:
        gain, loss, q = budget(rows, api, sweep)
        yield [label(api, sweep), f"{gain:,}", f"{loss:,}",
               "none" if q is None else f"{100*float(q):.4f}%"]


def build(a, results):
    parts = ["# Observed order on six paired requests"]
    add = parts.append
    pairs = [pair_name(k) for k in replay.PAIRS]
    add("Read the [setup and limitations](METHOD.md) before interpreting these measurements. "
        "A ratio below one favors the numerator. The first two tables use a fixed pair order. "
        "The last column lists six corresponding counts of strict losses out of 24 blocks each. "
        "No matched call or matched total tied exactly.")
    add("## All set comparisons")
    add("For each block, sum the query times of each arm on the indicated requests and divide. "
        "The table shows the geometric mean over 24 paired blocks. Overall uses all six queries. "
        "S and V invoke the same implementation under separate labels.")
    add(grid(["Set", "API", *pairs, "Slower /24 in column order"],
             matrix(results["ratios"], "subset", replay.TRIOS)))
    add("## All individual requests")
    add("The same computation on one matched request per block. "
        "Each loss is recoverable with its exact nanosecond clocks from the replay.")
    add(grid(["Case", "API", *pairs, "Slower /24 in column order"],
             matrix(results["keys"], "key", replay.CASES)))
    add("## Work observed in diagnostics")
    add("For each request the recorded counters agreed across both APIs and both passes. "
        "Candidates are outer × inner witness occurrences. Matches count distinct hit cells. "
        "Keys count distinct complete ordering tuples. Each packed entry gives runs and "
        "distribution passes. V and S report their ordinary packed work after fallback. "
        "X reports that work for late requests and the inner count, emission positions and "
        "mixed prefix count for direct execution. This table gives no timed route counts.")
    add(grid(["Case", "Candidates", "Matches", "Rows", "Keys", "F", "V and S", "X"], work(a)))
    add("F retains the same run count within each pair. Its late member adds a distribution "
        "pass in ridge and dense, and two in fold. The fallback sort on V and S also changes "
        "in ridge and dense. Thus a difference between the paired timings can include changed "
        "sorting work.")
    add("## Sensitivity to order")
    add("Earlier and Later split blocks by which arm of the contrast launched first within "
        "the API. Rust leads and HTTP leads split by the leading API. Forward and Reversed "
        "split by the two orientations of the schedule. Each column uses 12 blocks. "
        "The final column counts adjacent reversal pairs whose geometric mean exceeded one. "
        "The export also reports this breakdown for every case, pair and union.")
    add(grid(["API", "Set", "Ratio", "Earlier", "Later", "Rust leads", "HTTP leads",
              "Forward", "Reversed", "Slower /12"], sensitivity(results["ratios"])))
    add("### Every individual comparison that changes direction")
    changes = list(order_changes(results["keys"]))
    sham = sum(row[2] == "S/V" for row in changes)
    add(f"In {len(changes)} of {len(results['keys'])} individual case contrasts the two order "
        f"splits strictly straddled one. Of these, {sham} compared identical S and V settings. "
        "This descriptive screen uses the reported six-place means. Both launch orders "
        "remain in the complete results. An order association alone cannot identify a cause.")
    add(grid(["API", "Case", "Pair", "All blocks", "Numerator first", "Denominator first"], changes))
    add("## Interaction between legal and late requests")
    add("Divide each legal ratio by the corresponding late ratio within a block, then take the "
        "geometric mean. Trios compares the two block totals. The other rows pair individual "
        "cases. Values below one indicate a lower relative time on the legal side.")
    add(grid(["API", "Scope", *pairs], interaction(results["interaction"])))
    add("## Latency and serial throughput")
    add("All latency columns are milliseconds. Quantiles use nearest ranks over the indicated "
        "requests and 24 blocks. At 72 observations the p99 equals the maximum. QPS divides "
        "the number of calls by summed query time. HTTP includes a fresh connection and "
        "response transfer. Rust excludes result destruction and export.")
    add(grid(["API", "Set", "Arm", "Calls", "p50", "p95", "p99", "Max", "QPS"],
             rates(results["latency"])))
    add("## Process and memory measurements")
    add("Each row aggregates 24 fresh processes. Each process handled all six requests twice. "
        "Wall time is the median duration per process. Serial QPS uses summed query clocks. "
        "Wall QPS uses summed process wall clocks. Peak RSS is the median of the 24 process peaks. "
        "Max RSS is the largest peak. Drop sums the native destruction times.")
    add(grid(["API", "Arm", "Calls", "Wall ms", "Serial QPS", "Wall QPS", "Peak MiB", "Max MiB",
              "Drop ms"], process_rows(a)))
    add("The ratios below divide matched within-block process measurements and take their "
        "geometric mean. Higher counts the blocks in which the numerator exceeded the denominator. "
        "Query time includes both passes across all six cases.")
    add(grid(["API", "Pair", "Peak RSS", "Higher /24", "Wall", "Higher /24", "Query", "Higher /24"],
             process_effects(results["worker_ratios"])))
    add("## Exploratory cost of late failures")
    add("This post hoc calculation compares X with F by reweighting measured total query clocks. "
        "Gain is F minus X over the legal requests. Cost is X minus F over the same number of "
        "late requests. The last column gives the late fraction where these two sums balance, "
        "assuming equal profile frequencies within each trio. If gain is negative, even the "
        "all-legal sum favors F.")
    add(grid(["API", "Legal gain ns", "Late cost ns", "Break-even late fraction"],
             mixtures(results["blocks"])))
    add("For a hypothetical fraction q of late calls, the modeled saving is proportional to "
        "(1 − q) × gain − q × cost. The crossing is gain / (gain + cost) for positive gain. "
        "This uses pooled arithmetic totals. The registered comparisons above use paired "
        "geometric means. Reordering or changing the mix could change the costs themselves. "
        "The fraction is a sensitivity calculation with no estimate of deployment prevalence.")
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
