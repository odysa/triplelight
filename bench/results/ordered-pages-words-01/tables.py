"""Build or check the human-readable tables from normalized records."""

import argparse
from itertools import product
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import replay


def grid(head, rows):
    lines = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    for row in rows:
        replay.check(len(row) == len(head), "table width")
        lines.append("| " + " | ".join(map(str, row)) + " |")
    return "\n".join(lines)


def duration(x):
    return f"{x / 1000:,.1f}"


def ratio(x):
    return f"{x:.4f}"


def span(x, y):
    return f"{x:.4f}–{y:.4f}"


def label(pair):
    return pair[0] + "/" + pair[1]


def sweep(api, s):
    return ("Rust" if api == "rust" else "HTTP") + (" repeat" if s else " first")


def headline(data):
    return [r for r in data if r.get("cohort", "all") == "all" and r["xy"] in replay.PAIRS[:4]]


def metrics(data):
    full = headline(data["effects"])
    endpoint = {(v["panel"], v["api"], v["sweep"], v["mode"]): v for v in data["endpoints"]}
    for r in full:
        key = r["panel"], r["api"], r["sweep"]
        x, y = (endpoint[key + (m,)] for m in r["xy"])
        yield [r["panel"], sweep(r["api"], r["sweep"]), label(r["xy"]),
               *[ratio(r[k]) for k in ("ea", "suite", "p50", "p95", "p99")],
               ratio(x["p99"] / y["p99"]), ratio(r["p99_worst"]), r["p99_losses"],
               r["action_losses"], f"{r['paired_call_losses']:,}/{r['paired_calls']:,}"]


def sensitivity(data):
    controls = {(v["panel"], v["api"], v["sweep"], v["xy"]): v for v in data["controls"]}
    for r in headline(data["effects"]):
        key = r["panel"], r["api"], r["sweep"], r["xy"]
        control = controls[key]
        yield [r["panel"], sweep(r["api"], r["sweep"]), label(r["xy"]), r["mirrors_lower"],
               span(r["omit_min"], r["omit_max"]),
               *[ratio(r[k]) for k in ("x_first", "y_first", "api_first", "api_second", "early", "late")],
               ratio(control["exclude_sweep_first"]), ratio(control["exclude_sweep_first_quartet"]),
               ratio(control["plus_drop_equal_action_geo"]) if r["api"] == "rust" else "n/a"]


def action_ranges(data):
    demand = {int(r["action"]): int(r["matched_cells"]) for r in replay.table("requests")}
    order = sorted(demand, key=lambda a: (demand[a], a))
    buckets = [order[j:j+10] for j in range(0, 40, 10)]
    ranges = [f"{demand[g[0]]}–{demand[g[-1]]}" for g in buckets]
    groups = {}
    for r in data["actions"]:
        k = r["panel"], r["api"], r["sweep"], r["xy"]
        groups.setdefault(k, {})[r["action"]] = r["ea"]
    rows = []
    for (p, api, s, pair), values in groups.items():
        if pair not in replay.PAIRS[:4]:
            continue
        means = [replay.geometric(values[a] for a in b) for b in buckets]
        worst = max(values, key=values.get)
        rows.append([p, sweep(api, s), label(pair), *map(ratio, means),
                     sum(v > 1 for v in values.values()), worst, ratio(values[worst])])
    return grid(["Panel", "API", "X/Y", *ranges, "Slower /40", "Worst action", "Worst ratio"], rows)


def build(data):
    panels = replay.PANELS
    cells = list(product(panels, replay.APIS, replay.SWEEPS))
    ea = {(r["panel"], r["api"], r["sweep"], r["xy"], r["cohort"]): r["ea"]
          for r in data["effects"]}
    text = ["# Ordered pages from reachability words · full timing tables"]
    add = text.append
    add("Read the [protocol](METHOD.md) before comparing cells. Each X/Y entry divides X time "
        "by Y time on matched calls. A value below one favors X. Rust measures native execution. "
        "HTTP includes a fresh connection and complete response read. The two APIs have "
        "different clock boundaries.")
    add("## Complete treatment matrix")
    add("The fixed estimator sums each action’s clocks in a block, then takes the geometric "
        "mean of 40 action ratios and the geometric mean across ten blocks. The first three "
        "columns isolate word delivery, the change to deferred remapping and their combination. "
        "S/C repeats the same clip implementation under two labels. The last four compare "
        "against ordinary execution on the same build.")
    add(grid(["Panel", "API", *map(label, replay.PAIRS)], (
        [p, sweep(a, s), *[ratio(ea[p, a, s, pair, "all"]) for pair in replay.PAIRS]]
        for p, a, s in cells)))
    add("## Tails and principal contrasts")
    add("EA is the equal-action estimate. Suite uses total query time instead. p50, p95 and p99 "
        "use geometric means of nearest-rank quantile ratios computed within each block. Pooled "
        "p99 takes the quantile across ten blocks per arm before division. Worst p99 is the largest "
        "block ratio. The p99 losses column counts slower blocks out of ten. The next two columns "
        "count slower action-blocks out of 400 and individual slower matched calls. Ties are "
        "preserved separately in the downloadable tables.")
    add(grid(["Panel", "API", "X/Y", "EA", "Suite", "p50", "p95", "p99", "Pooled p99",
              "Worst p99", "p99 losses", "Actions /400", "Slower calls"], metrics(data)))
    add("## All matched losses and ties")
    add("Each pair shows strict losses / exact ties. Subtract both counts from Calls "
        "to obtain the faster count for that pair. The ten columns reuse the same five arms. "
        "See [loss commitments](measurements/reference_losses.tsv) for total and maximum "
        "excess nanoseconds. The replay exports every strict loss.")
    complete = {(r["panel"], r["api"], r["sweep"], r["xy"]): r
                for r in data["effects"] if r["cohort"] == "all"}
    def loss_rows():
        for p, a, s in cells:
            values = [complete[p, a, s, pair] for pair in replay.PAIRS]
            calls = {v["paired_calls"] for v in values}
            replay.check(len(calls) == 1, "loss denominator")
            yield [p, sweep(a, s), calls.pop(), *[
                f"{v['paired_call_losses']}/{v['paired_call_ties']}" for v in values]]
    add(grid(["Panel", "API", "Calls", *map(label, replay.PAIRS)], loss_rows()))
    add("## Reversals and order")
    add("The first numeric column counts reversal pairs with a geometric mean below one. "
        "Omit one shows the range after dropping one pair. X or Y first groups by within-API "
        "order. Lead and Follow group by API order. Early and Late use blocks 0–4 and 5–9. "
        "Skip 1 and Skip 4 remove the first call and first quartet of each sweep. Plus drop "
        "adds the native result-drop duration. These diagnostics retain the registered estimates above.")
    add(grid(["Panel", "API", "X/Y", "Pairs /5", "Omit one", "X first", "Y first", "Lead", "Follow",
              "Early", "Late", "Skip 1", "Skip 4", "Plus drop"], sensitivity(data)))
    add("## Sham sensitivity")
    add("For a fixed candidate and metric, choose either C or S independently in each block. "
        "The minimum and maximum over all 1,024 assignments follow from pointwise extrema. "
        "Balanced uses exactly five of each label. Omit one also deletes one reversal pair. "
        "The last columns count blocks strictly faster than both labels or slower than both. "
        "These are control choices on the same observations. They supply no confidence interval.")
    add(grid(["Panel", "API", "Arm", "All choices", "Balanced 252", "Omit one", "Faster /10", "Slower /10"], (
        [r["panel"], sweep(r["api"], r["sweep"]), r["mode"], span(r["any_min"], r["any_max"]),
         span(r["balanced_min"], r["balanced_max"]),
         span(r["min_after_deleting_mirror"], r["max_after_deleting_mirror"]),
         r["lower_than_both"], r["higher_than_both"]]
        for r in data["sham"] if r["cohort"] == "all")))
    add("## Eligibility and transpose control")
    add("Direct eligibility follows from the frozen orientation of 39 actions. In the remaining "
        "action both D and W use an eager transpose. Variation in that D/W comparison is a "
        "useful warning when interpreting a small difference elsewhere. One action alone "
        "cannot identify a cause. The primary estimate retains all 40.")
    add(grid(["Panel", "API", "D/W all", "D/W direct", "D/W transpose",
              "D/C all", "D/C direct", "D/C transpose"], (
        [p, sweep(a, s), *[ratio(ea[p, a, s, pair, cohort])
                          for pair in ("DW", "DC") for cohort in replay.COHORTS]]
        for p, a, s in cells)))
    add("## Absolute clocks and rates")
    add("Nearest-rank quantiles pool all ten blocks within each API, sweep and arm. "
        "Service queries per second divide calls by the summed query clocks. Native drop "
        "time remains separate. The maximum records the largest single observation.")
    add(grid(["Panel", "API", "Arm", "Calls", "p50 µs", "p95 µs", "p99 µs", "Max µs", "QPS"], (
        [r["panel"], sweep(r["api"], r["sweep"]), r["mode"], r["calls"],
         *[duration(r[k]) for k in ("p50", "p95", "p99", "max_ns")], f"{r['qps']:,.1f}"]
        for r in sorted(data["endpoints"], key=lambda v: (
            list(panels).index(v["panel"]), replay.APIS.index(v["api"]), v["sweep"],
            replay.ARMS.index(v["mode"]))))))
    add("## Session and memory accounting")
    add("Ten sessions contribute both sweeps per row. The first query, logged readiness, wall time and peak "
        "resident bytes use medians. Max peak is the largest observed peak. Wall QPS includes "
        "setup, scratch preparation, export, validation and teardown. Drop is summed over "
        "both Rust sweeps in all ten sessions.")
    add(grid(["Panel", "API", "Arm", "Calls", "First µs", "Ready ms", "Wall ms", "Wall QPS", "Peak MiB",
              "Max peak MiB", "Drop ms"], (
        [r["panel"], "Rust" if r["api"] == "rust" else "HTTP", r["arm"], r["calls"],
         duration(r["first_median_ns"]), f"{r['readiness_median_ns']/1e6:,.2f}",
         f"{r['wall_median_ns']/1e6:,.2f}", f"{r['wall_qps']:,.1f}",
         f"{r['peak_median_bytes']/2**20:,.2f}", f"{r['peak_max_bytes']/2**20:,.2f}",
         f"{r['drop_ns']/1e6:.3f}" if r["api"] == "rust" else "n/a"]
        for r in data["processes"])))
    add("## Exploratory action sizes")
    add("This grouping was added after seeing the random panel. The four columns partition all "
        "40 actions by matching-cell count, with ten actions per group. Each value averages "
        "the per-action ratios geometrically. The first size group coincides with one source "
        "project, so the observed differences cannot isolate a size effect. The last columns "
        "show the number of slower actions and the worst action by its ten-block geometric mean. "
        "Action numbers use the same zero-based public order as the requests table.")
    add(action_ranges(data))
    return "\n\n".join(text) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--check", action="store_true", help="Verify the supplied TABLES.md")
    args = parser.parse_args()
    rows, _ = replay.run()
    text = build(rows)
    if args.check:
        replay.check((ROOT / "TABLES.md").read_text(encoding="utf-8") == text, "table drift")
        print("All timing tables match.")
    else:
        print(text, end="")


if __name__ == "__main__":
    main()
