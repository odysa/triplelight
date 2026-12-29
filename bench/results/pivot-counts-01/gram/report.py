"""Generate the public tables from integer observations only."""
from math import prod
from statistics import median

ARMS = {0: "E0", 16: "H16", 64: "T64"}
PHASES = {"build": "Build", "cold": "Cold", "reopen": "Reopen"}
MIB = 1 << 20
NS = 10**9


def table(title, columns, rows):
    header = columns.split("|")
    lines = [f"## {title}", "", "| " + " | ".join(header) + " |",
             "|" + "---|"*len(header)]
    for row in rows:
        if len(row) != len(header):
            raise ValueError("table width")
        lines.append("| " + " | ".join(map(str, row)) + " |")
    return "\n".join(lines)


def group(data, cutoff, phase):
    return [t[phase] for t in data["trials"] if t["cutoff"] == cutoff]


def seconds(value):
    return f"{value/NS:.6f}"


def mib(value):
    return f"{value/MIB:,.2f}"


def span(values):
    lo, hi = min(values), max(values)
    return f"{lo:,}" if lo == hi else f"{lo:,}–{hi:,}"


def total(row):
    return row["total_ns"]


def ratios(candidate, control):
    values = [a/b for a, b in zip(candidate, control, strict=True)]
    return values, prod(values)**(1/len(values))


def horizon(a, e):
    """Largest number of reopens for which one build and one cold batch still break even."""
    saved = total(e["build"]) - total(a["build"]) + total(e["cold"]) - total(a["cold"])
    loss = total(a["reopen"]) - total(e["reopen"])
    if loss <= 0 or saved < 0:
        raise ValueError("unexpected crossover direction")
    return saved//loss


def timings(data):
    sections = []
    rows = []
    paired = []
    for phase, label in PHASES.items():
        control = [total(d) for d in group(data, 0, phase)]
        for cutoff, name in ARMS.items():
            samples = group(data, cutoff, phase)
            values = [total(d) for d in samples]
            outer = [d["outer_ns"] for d in samples]
            ds = [x-y for x, y in zip(values, control, strict=True)]
            by_block, ratio = ratios(values, control)
            change = f"{(ratio-1)*100:+.2f}%" if cutoff else "reference"
            count = data["geometry"]["triples"] if phase == "build" else data["coverage"]["pairs"]
            rate = count*NS/median(values)
            rows.append([label, name, seconds(median(values)), seconds(median(outer)),
                         f"{ratio:.5f}", change, seconds(median(ds)), f"{rate:,.2f}"])
            if cutoff:
                paired.append([label, name, *(f"{x:.6f}" for x in by_block), f"{ratio:.6f}"])
    sections.append(table("Elapsed time", "Phase|Arm|Trace s|Outer s|Ratio|Change|Paired Δ s|Rate/s", rows))
    sections.append(
        "Trace and outer columns are medians of six observations. The ratio is the geometric mean "
        "of within-block trace time divided by E0 time. Change uses that ratio. Δ is the median "
        "of the six paired differences in seconds. Rates divide the input triple count for builds "
        "or the 308-fragment batch size for reads by the median trace total. Each read includes "
        "a fresh process opening the snapshot and loading the sidecar.")
    rows = []
    for block, order in enumerate(data["schedule"]):
        names = [ARMS[x] for x in order]
        times = [seconds(total(group(data, t, p)[block])) for p in PHASES for t in ARMS]
        rows.append([block, " ".join(names), " ".join(names[::-1]), *times])
    columns = "|".join(f"{p} {a}" for p in PHASES.values() for a in ARMS.values())
    sections.append(table("All primary totals in seconds", "Block|Build order|Read order|"+columns, rows))
    sections.append("All builds ran first, in block order 0 through 5. Read services ran in block "
                    "order 5 through 0. Each service ran cold first and reopened second.")
    sections.append(table("Paired elapsed time divided by E0", "Phase|Arm|0|1|2|3|4|5|Geometric mean",
                          paired))
    rows = []
    for phase in PHASES:
        for cutoff, name in ARMS.items():
            samples = group(data, cutoff, phase)
            stages = [seconds(median(s)) for s in zip(*(r["stages_ns"] for r in samples), strict=True)]
            if phase == "build":
                stages.insert(2, "—")
            else:
                stages.insert(1, "—")
                stages.insert(3, "—")
            rows.append([PHASES[phase], name, *stages])
    sections.append(table("Median trace intervals in seconds",
                          "Phase|Arm|Open|Census|Load|Gram|Publish or batch|Finish", rows))
    sections.append("Intervals use successive clock differences. Component medians need not add to the "
                    "median total. Publish includes file sync. The batch includes input parsing, term "
                    "resolution, count evaluation and output flush. Finish covers remaining checks, "
                    "reporting and cleanup up to the last trace mark.")
    secondary = []
    for phase in ("cold", "reopen"):
        for section, i in (("Load", 1), ("Batch", 2)):
            def intervals(t):
                return [r["stages_ns"][i] for r in group(data, t, phase)]
            for cutoff in (16, 64):
                terms, mean = ratios(intervals(cutoff), intervals(0))
                secondary.append([PHASES[phase], section, ARMS[cutoff],
                                  *(f"{x:.3f}" for x in terms), f"{mean:.3f}"])
    sections.append(table("Load and batch time divided by E0",
                          "Phase|Interval|Arm|0|1|2|3|4|5|Geometric mean", secondary))
    sections.append(
        "These secondary ratios isolate the sidecar load and the 308-fragment answer interval. "
        "E0's median answer interval was about 3 ms cold and 1.3 ms on reopen. This small "
        "denominator makes the batch ratios far larger than the full process comparisons. "
        "The experiment measured no individual fragment latency.")
    return sections


def storage(data):
    g = data["geometry"]
    rows, mem, wire, work = [], [], [], []
    for a in data["arms"]:
        name = ARMS[a["cutoff"]]
        rows.append([name, *(f"{a[k]:,}" for k in ("deferred_pivots", "deferred_features",
                     "explicit_pairs", "deferred_pairs", "matrix_nonzero")),
                     f"{100*a['deferred_pairs']/g['strict_products']:.2f}%"])
        post = a["core_bytes"] - a["matrix_bytes"] - 104*g["diagonal_slots"] - 2*a["deferred_pivots"]
        mem.append([name, f"{sum(a['tiles']):,}", f"{a['matrix_bytes']:,}", f"{post:,}",
                    f"{2*a['deferred_pivots']:,}", f"{a['core_bytes']:,}", mib(a["core_bytes"])])
        wire.append([name, f"{a['strict_bytes']:,}", f"{a['posting_bytes']:,}",
                     f"{a['file_bytes']:,}", mib(a["file_bytes"]),
                     f"{a['file_bytes']/data['arms'][0]['file_bytes']:.3f}"])
        work.append([name, f"{a['decoded_postings']:,}", f"{a['matched_rows']:,}",
                     a["panel_corrections"]])
    shared = 62 + 16*g["predicates"] + g["diagonal_bytes"] + g["diagonal_slots"] + 32
    return [
        table("Work per build", "Arm|Deferred pivots|Deferred features|Explicit products|Deferred products|Nonzero explicit cells|Deferred share", rows),
        f"Every build visits {g['pivots']:,} pivots and performs {g['diagonal_products']:,} diagonal "
        f"updates. The {g['strict_products']:,} off-diagonal products count pivot-level pairs before "
        "aggregation. Deferring a product avoids that update at build time. Only requested pairs "
        "are evaluated later.",
        table("Core accounting in bytes", "Arm|Allocated tiles|Matrix|Posting capacity and jumps|Row checks|Charged total|Total MiB", mem),
        f"Each total also includes {104*g['diagonal_slots']:,} bytes of common column, diagonal and "
        "scratch charges. The limit was 1,600 MiB. Row checks reserve space needed by the loader. "
        "Core accounting excludes other process memory.",
        table("Published file size", "Arm|Strict triangle bytes|Encoded posting bytes|File bytes|MiB|File / E0", wire),
        f"All files include {shared:,} further bytes for the header, predicate census, diagonal, "
        "column terminators and footer. All six builds within each arm produced the same byte digest. "
        f"The 18 published files totaled {6*sum(a['file_bytes'] for a in data['arms']):,} logical bytes.",
        table("Observed work in each 308-fragment batch", "Arm|Postings decoded|Matching deferred rows|Fragments needing a correction", work),
        "Counter values were constant across all twelve batches per arm. A posting may be decoded "
        "repeatedly for different requests. Matching rows count equal deferred pivot positions. "
        "The correction column compares the stored explicit contribution with the checked count. "
        "It measures how often omitting deferred work would undercount."
    ]


def resources(data):
    child, group_rows, files = [], [], []
    for phase, label in PHASES.items():
        for cutoff, name in ARMS.items():
            ds = group(data, cutoff, phase)
            cpu = [f"{median(s[k] for s in ds)/1e6:.6f}" for k in ("user_us", "system_us", "group_us")]
            child.append([label, name, *cpu, f"{max(s['rss_kib'] for s in ds):,}",
                          *(span([s["blocks"][i] for s in ds]) for i in (0, 1))])
            sample = [s["sample"] for s in ds]
            group_rows.append([label, name, mib(max(s[1] for s in sample)),
                               mib(max(s["peaks"][1] for s in ds)),
                               f"{sum(s[3] for s in sample):,} / {sum(s[0] for s in sample):,}",
                               f"{max(s[2] for s in sample)/1e6:.3f}"])
            if phase == "build":
                files.append([name, *(span([s["output"][i] for s in ds]) for i in range(4))])
    peak = max(r["build"]["peaks"][1] for r in data["trials"])
    return [
        table("CPU, child memory and block counters",
              "Phase|Arm|User s|System s|Group CPU s|Peak child KiB|Input blocks|Output blocks", child),
        "CPU columns are medians. Child RSS is the maximum of six child peaks. Block counters "
        "show their full ranges. Child figures come from wait4. Group CPU also includes supervisor "
        "activity within the observation window. Device byte counts are unavailable.",
        table("Memory pressure under a 12 GiB ceiling",
              "Phase|Arm|Sample max MiB|Group peak MiB|Samples ≥99% / total|Largest gap ms", group_rows),
        f"The largest build peak was {peak:,} bytes, {mib((12 << 30)-peak)} MiB below the limit. "
        "All 18 builds had samples at or above 99% of the limit. Sample counts do not establish "
        "duration. Group peaks include setup and charged file cache. Reopen peaks include the preceding "
        "cold child. All recorded memory event deltas, swap peaks and CPU throttled times were zero.",
        table("Temporary and published space in bytes",
              "Arm|Sampled staging max|Logical peak|Allocated peak|Final allocated", files),
        "Ranges summarize six builds. Logical and allocated peaks include the final observation. "
        "Staging and final paths referring to the same inode count once. All staging paths were gone "
        "at completion. Sampling can miss short peaks."
    ]


def checks(data):
    c, g, m = data["coverage"], data["geometry"], data["moments"]
    outcomes = [[a, *(len(group(data, t, p)) for p in PHASES), 0, 0, 0, 0, 0, 0]
                for t, a in ARMS.items()]
    decisions = []
    for label, k in [("Distinct fragments", "moments_panel"), ("Whole queries", "moments_whole")]:
        within, over, uncertain_low, uncertain_high, exact = c[k]
        decisions.append([label, exact, within, over, uncertain_low, uncertain_high,
                          within+uncertain_low, over+uncertain_high])
    return [
        table("Completion by arm", "Arm|Build OK|Cold OK|Reopen OK|Timed out|Memory limited|Rejected|Failed|Wrong|Blocked", outcomes),
        f"Failure columns cover all three phases. Each of {c['gram_batches']} batches matched the "
        f"independent reference on all {c['pairs']} fragments. That gives {c['gram_batches']*c['pairs']:,} "
        "comparisons against one panel. Repetition adds no independent reference cases.",
        table("Count accuracy and the earlier interval screen",
              "Population|Prior points|Prior within|Prior above|Open now within|Open now above|Exact within|Exact above", decisions),
        f"The threshold was {c['cap']:,} rows, inclusive for within. Prior points are included in the "
        "two prior decision columns. The open columns split old undecided cases by their now-checked "
        f"counts. All prior intervals contained the reference. The {c['whole']} whole cases are a "
        f"subset of the {c['pairs']} fragments. Previous controls gave {c['historical_lengths']} exact "
        "lengths and six threshold-only checks. The independent count reference now covers all 32.",
        f"The earlier six-flag moment summary used {m['file_bytes']:,} file bytes and "
        f"{m['matrix_bytes']:,} slot bytes. Its single observed build and screen had trace totals "
        f"of {seconds(m['trace_ns'][0])} and {seconds(m['trace_ns'][1])} s and outer totals of "
        f"{seconds(m['outer_ns'][0])} and {seconds(m['outer_ns'][1])} s. Its shared cgroup reached "
        f"12 GiB and recorded {m['max_events']:,} max events. It ran without controlled eviction. "
        "The measurements provide historical context only. The counts and file sizes are directly comparable.",
        f"The moment fold matched {g['diagonal_slots']:,} diagonal slots with sum "
        f"{g['diagonal_sum']:,}. The recorded cross-arm checks agreed on outgoing square mass "
        f"{g['outgoing_square']:,}, incoming square mass {g['incoming_square']:,} and joint mass "
        f"{g['cross_mass']:,}. Two weighted comparisons also agreed. Agreement of projections alone "
        "cannot prove every cell equal."
    ]


def sensitivity(data):
    rows = []
    for t in (16, 64):
        bounds = [horizon(data["trials"][3*b + (1 if t == 16 else 2)], data["trials"][3*b])
                  for b in range(6)]
        rows.append([ARMS[t], *bounds])
    return [
        table("Exploratory reuse calculation", "Arm|0|1|2|3|4|5", rows),
        "Each entry is the largest integer k for which the arm costs at most E0 in the same block "
        "under the sum build + cold + k × reopen. The calculation holds each observed trace duration "
        "fixed. Only one reopen was measured for each file. These crossings illustrate sensitivity "
        "to reuse and provide no prediction for a long-lived process."
    ]


def render(data):
    return "\n\n".join([
        "# Exact Gram synopsis results",
        "Both cutoffs shortened every cold build and increased every cold and reopened batch time "
        "relative to E0. The lower cutoff saved the most build work and incurred the largest "
        "storage and read costs. Each arm returned identical counts.",
        *timings(data), *storage(data), *resources(data), *checks(data), *sensitivity(data)
    ]) + "\n"
