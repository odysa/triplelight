"""Render a numerical reading guide from the same tables as the diagrams."""
import design as d


def fraction(n, total):
    return f"{n}/{total}"


def coverage(phases, lifecycle):
    yield "| Panel | Engine | Count checks passed | Query matches | Wrong | Blocked | Other | Timed |"
    yield "|---|---|---:|---:|---:|---:|---:|---:|"
    for row in phases:
        if row["phase"] != "all" or row["cohort"] != "all_labels":
            continue
        suite, engine = row["suite"], row["engine"]
        starts = [r for r in lifecycle if (r["suite"], r["engine"]) == (suite, engine)]
        gates = fraction(sum(r["gate_matches"] for r in starts), sum(r["gate_calls"] for r in starts))
        matches = fraction(row["matched"], row["scheduled"])
        yield (f'| {suite} | {engine} | {gates} | {matches} | {row["wrong"]} | {row["blocked"]} | '
               f'{row["other"]} | {row["elapsed_count"]} |')


def ratios(mode, pairs):
    yield "| Panel | Pair | Eligible labels | First below 1 | Second below 1 | Warm below 1 | Six-call total below 1 | Warm range |"
    yield "|---|---:|---:|---:|---:|---:|---:|---:|"
    for suite in d.suite_order(mode):
        for trial in (1, 2):
            group = [r for r in pairs if (r["suite"], r["pair"]) == (suite, trial)]
            eligible = fraction(sum(r["strict_label"] for r in group), len(group))
            line = [suite, str(trial), eligible]
            for name in ("first_ox_over_tl", "second_ox_over_tl", "ox_over_tl", "sum_6_ox_over_tl"):
                values = [r[name] for r in group if r[name] is not None]
                line.append(fraction(sum(v < 1 for v in values), len(values)))
            warm = [r["ox_over_tl"] for r in group if r["ox_over_tl"] is not None]
            line.append(f"{min(warm):.2f}–{max(warm):.2f}" if warm else "—")
            yield "| " + " | ".join(line) + " |"


def distributions(phases):
    yield "| Panel | Ordinal | Engine | Included / assigned | p50 ms | p95 ms | p99 ms |"
    yield "|---|---|---|---:|---:|---:|---:|"
    order = {"first": 1, "second": 2, "warm": 3}
    common = [r for r in phases if r["phase"] in order and r["cohort"] == "strict_common"]
    for row in sorted(common, key=lambda r: (r["suite"], order[r["phase"]])):
        count = fraction(row["matched"], row["scheduled"])
        line = [row["suite"], row["phase"], row["engine"], count]
        for pct in (50, 95, 99):
            val = row[f"matched_p{pct}_ns"]
            line.append(f"{val/1e6:.3f}" if val is not None else "—")
        yield "| " + " | ".join(line) + " |"


def exclusions(phases):
    ox = next(r for r in phases if r["suite"] == d.SHAPE and r["engine"] == d.OX
              and r["phase"] == "all" and r["cohort"] == "all_labels")
    wasted = ox["elapsed_sum_ns"] - ox["matched_sum_ns"]
    yield ("**Q3 stays excluded.** The Oxigraph endpoint returned all 12 answers. Their lexical forms "
           f"failed strict comparison. Those calls took {wasted/1e9:.3f} s in total and remain in "
           "the full elapsed accounting. The failure removes Q3 for both engines from the common panel.")
    yield ""
    yield ("Each Oxigraph Shapes start retained one mismatch export. Its wire receipt recurred for all six calls "
           "in that start. The two files were identical. In each file, all ten product terms matched "
           "the reference in order. The ten ratio terms kept the same XML Schema float datatype. "
           "Jena used an integral decimal spelling with a trailing decimal point and zero. Oxigraph used "
           "the integral spelling alone. All ten pairs represented exactly the same rational numbers "
           "and binary32 values. This explains the observed disagreement without changing the grade. "
           "Repeated receipts give 120 affected row occurrences and only ten distinct row comparisons.")


def summary(pairs, lifecycle):
    explore = [r for r in pairs if r["suite"] == d.EXPLORE]
    total = len(explore)
    first = sum(r["first_ox_over_tl"] < 1 for r in explore)
    warm = sum(r["ox_over_tl"] > 1 for r in explore)
    gross = sum(r["sum_6_ox_over_tl"] < 1 for r in explore)
    servers = {(r["suite"], r["pair"], r["engine"]): r["http_sampled_max_rss_bytes"] for r in lifecycle}
    samples = [(suite, i) for suite in (d.EXPLORE, d.SHAPE) for i in (1, 2)]
    smaller = sum(servers[suite, i, d.OX] < servers[suite, i, d.TL] for suite, i in samples)
    return (f"On Explore, TripleLight had lower warm medians in {warm}/{total} comparisons. "
            f"Oxigraph had lower first-call latency in {first}/{total} and lower total latency over "
            f"all six calls in {gross}/{total}. Across the two panels, "
            f"Oxigraph had lower sampled server RSS in {smaller}/{len(samples)} process pairs. "
            "The separate Shapes panel has one lexical disagreement on 12 calls.")


def concentration(pairs):
    labels = {"q010", "q013"}
    rows = [r for r in pairs if r["suite"] == d.EXPLORE]

    def share(arm):
        key = arm + "_warm_sum_ns"
        return sum(r[key] for r in rows if r["label"] in labels) / sum(r[key] for r in rows)

    return ("**Sensitivity to the query mix.** Two labels selected after inspection, q010 and q013, "
            f"contributed {share('ox'):.2%} of Oxigraph’s Explore warm time and {share('tl'):.2%} of "
            "TripleLight’s. Each label had equal weight in the schedule. These shares use sums of "
            "durations for both starts. Both labels remain in all primary results.")


def render(mode, pairs, phases, lifecycle):
    http = mode == "HTTP"
    title = ("Loopback HTTP on BSBM Explore and three BI shapes" if http else
             "Embedded Rust on BSBM Explore with owned solutions")
    out = [f"# {title}", ""]
    if http:
        out.extend([summary(pairs, lifecycle), ""])
    out.extend(coverage(phases, lifecycle))
    out.extend([
        "",
        "Each process starts with a fresh image. For a given panel, pair 1 runs TripleLight then "
        "Oxigraph. Pair 2 reverses the order. Both engines run the same captured queries serially. "
        "Each pass issues three consecutive calls per label, then moves to the next label. "
        "Pass 1 supplies ordinals 0–2 and pass 2 supplies 3–5. Warm combines ordinals 2–5.",
        "",
        "**Explore** uses 20 distinct SELECTs from the 25-request BSBM Tools 0.2 driver mix "
        "with seed 808080. The capture excludes DESCRIBE and CONSTRUCT. Nine SELECTs request "
        "ordering. One sweep has 170 result rows. The 28,500-product graph contains "
        "10,102,032 distinct triples in 2,621,082,809 input bytes. Four starts × two passes "
        "× 20 labels × three calls give 480 assignments.", "",
    ])
    if http:
        out.extend([
            "**Shapes** uses three ordered BI-style requests over a separate generated graph of "
            "9,207,080 triples in 1,256,488,391 bytes. One sweep has 30 rows. Four starts × two passes "
            "× three labels × three calls give 72 assignments. These are operator examples. "
            "Neither panel reports an official BSBM score.", "",
            *exclusions(phases), "",
        ])
    else:
        out.extend(["This single capture does not establish an official BSBM score.", ""])
    out.extend([
        "## Paired comparisons", "",
        "The registered contrast is the ratio of warm medians for each label within each pair. "
        "The numerator is Oxigraph. A value below one means Oxigraph took less time. "
        "The median of four calls is the midpoint of the middle two durations. "
        "Each label requires all four healthy starts and 24 exact checks. A zero duration stays "
        "in the ledger. Ratios require both selected times to be positive.", "",
        *ratios(mode, pairs), "",
        *([concentration(pairs), ""] if http else []),
        "First and second refer to ordinals 0 and 1 per label in each start. They, the pass medians "
        "and the sum of all six query durations are descriptive checks. The count gate can warm "
        "pages. Labels share a process and the OS cache was left in place. Even the first call cannot establish cold-cache latency. "
        "Two process pairs and repeated queries give little information about run-to-run variation.",
        "",
        "![Warm medians in milliseconds and per-pair ratios](latency.svg)", "",
        "![Direction of each paired result on first and repeated calls](repeats.svg)", "",
        "## Strict common latency", "",
        "Nearest-rank percentiles pool matched calls within each panel, phase and engine after "
        "whole-label qualification. The included count is shown against every scheduled call in "
        "the same phase. Small p95 and p99 samples can both select the maximum.", "",
        *distributions(phases), "",
        "## Measurement boundaries", "",
        "All starts shared one Linux boot and the same four-CPU allocation, four Rayon threads, "
        "12 GiB service memory ceiling and zero swap. TripleLight used the default four-order "
        "external build with a 4,096 MiB target, separate verification and 6,144 MiB query cache. "
        "Oxigraph 0.5.14 used strict load, optimize, read-only queries and its native cache defaults. "
        "Cache budgets and physical access paths differ.", "",
    ])
    if http:
        out.extend([
            "Each endpoint answers one exact graph-count probe before timed requests. Readiness "
            "follows the individual server's readiness check. The query clock covers a loopback "
            "form POST through the complete JSON response and response close. Answer checking "
            "follows the clock. Repeated bytes save checking work only. The client has a 180 s "
            "socket inactivity timeout. Oxigraph also has a server timeout parameter. "
            "The experiment lacks a symmetric per-request wall deadline.", "",
        ])
    else:
        out.extend([
            "A separate Rust worker checks the graph count twice. Both exact exports are required "
            "before the workload worker opens its store. Each TripleLight worker uses its own "
            "copy of the prepared immutable base. Oxigraph opens the compacted image read-only. "
            "Both release workers use Rust 1.100.0 and mimalloc. The query timer includes parsing "
            "and materializing owned solutions. Every result is serialized and written outside "
            "the query timer. Destruction has its own timer. The worker wall interval also includes "
            "opening the store, exports and teardown. The probe and workload ceilings are 600 and "
            "1,800 seconds per process. These observations are separate from any HTTP run.", "",
        ])
    out.extend([
        "The strict reference is a saved Jena ARQ 5.4.0 result per label. Comparison preserves "
        "variable names, unbound slots, duplicate rows and RDF term objects. Only unordered "
        "queries allow row permutation. Different legitimate lexical choices or tied orderings "
        "can fail this check. Equal graph counts and matching selected answers cannot establish "
        "graph isomorphism.", "",
        "![Store size, preparation rate and memory by process start](resources.svg)", "",
        "The preparation rate divides input graph cardinality by TripleLight build time or "
        "Oxigraph load plus optimize time. Verification is reported separately. File lengths "
        "include store metadata. Stage peaks use child process resource accounting. "
        "The preparation sampler walks the image directory then waits 50 ms. Its visible and "
        "dot-path maxima count file lengths and the subset with a hidden path component. "
        "Short-lived files, external scratch and filesystem allocation can escape this measure. "
        "A zero hidden-file observation does not imply zero scratch space.", "",
    ])
    if http:
        out.extend([
            "Server RSS is the largest observation immediately after a three-call group. "
            "It can miss peaks during query evaluation. Comparing this sample to a loader peak "
            "or treating it as peak query memory would conflate different measurements.", "",
        ])
    out.extend([
        "## Offline replay", "",
        "Use Python 3.11 or later in this directory.", "",
        "~~~sh", f"python3 -IB ../replay.py {mode.lower()}", "python3 -IB ../test_replay.py", "~~~", "",
        "* `sessions.json` records all starts, resource stages and graph gates. Stage process CPU "
        "time is rounded to microseconds. Durations use nanoseconds and file sizes use bytes.",
        "* `attempts.csv` records every assignment in schedule order. Empty fields mean "
        "unavailable or inapplicable. `completed` requires an exact reference match.",
        "* `pairs.csv` includes paired warm medians, first and second calls and both per-pass "
        "medians along with warm and six-call sums. Blank paired times preserve exclusions.",
        "* `phases.csv` reports assignment and completion denominators before and after selection. "
        "The pass and warm subsets overlap.",
        "* `lifecycle.csv` separates preparation, count gates and workload. `matched_per_serial_query_s` "
        "divides exact answers by summed query durations including mismatches for complete starts. "
        "`session_matches_per_s` uses an enclosing clock including preparation, controls, bookkeeping "
        "and teardown. These are descriptive rates for this serial workload. Concurrency and "
        "sustainable endpoint throughput remain unmeasured.", "",
        "The replay checks schedule, resource arithmetic and pair eligibility, then regenerates "
        "all derived CSV files, diagrams and this guide in memory. It accepts `--pin` for "
        "an independently retained fingerprint of the numerical inputs. The projection omits "
        "engine binaries, graph data, requests, result bodies and private receipts. Public replay "
        "checks internal consistency. Independent regrading requires the retained evidence.", "",
    ])
    return "\n".join(out).encode("utf-8")
