"""Render the complete numerical report from verified observations."""

from checks import APIS, ENABLED, BUDGETS, LABELS, PHASES, need

from metrics import pct

NAMES = {"rust": "Embedded Rust", "http": "Loopback HTTP"}


def md(out, head, rows):
    out.append("| " + " | ".join(head) + " |")
    out.append("|---|" + "---:|" * (len(head) - 1))
    for row in rows:
        need(len(row) == len(head), "table dimensions")
        out.append("| " + " | ".join(map(str, row)) + " |")
    out.append("")


def ms(ns):
    return f"{ns / 1e6:,.1f}"


def census(s, out):
    out.extend(
        [
            "# Active-age pruning on a selected WDBench target",
            "",
            f"The four phases assigned {s['assignments']} calls to {s['services']} services. Independent reference checks recorded **{s['matches']} matches** and **{s['assignments'] - s['matches']} query memory limits**. Each interface had 78 matches and 40 limits. All the limits came from ordinary evaluation on one of the two patched builds. All 40 HTTP failures returned status 503.",
            "",
            "## Accounting for every request",
            "",
        ]
    )
    rows = []
    for phase in PHASES:
        p = s["phases"][phase]
        rows.append(
            [
                phase,
                *(
                    p[k]
                    for k in (
                        "workers",
                        "assigned",
                        "matches",
                        "memory_limits",
                        "accepted",
                        "blocked",
                        "acquisition_exit",
                        "audit_exit",
                    )
                ),
            ]
        )
    md(
        out,
        [
            "Phase",
            "Workers",
            "Calls",
            "Matches",
            "Limits",
            "Acceptances",
            "Blocked",
            "Run exit",
            "Audit exit",
        ],
        rows,
    )
    out.extend(
        [
            "An audit exit of 3 records the adverse outcomes. No assignment was retried, replaced or excluded. The workers exited normally in Rust and were stopped by SIGTERM after HTTP collection. Each phase had equally many launches of each interface.",
            "",
            "Both controls with the selector unset reached the memory limit on the target at every tested allowance. The diagnostic also included three single-relation queries at 1 GiB, each once per build, switch state and interface. All 24 matched their independent 30-, 46- or 204-row answer with no union marker.",
            "",
            "A direct match requires both a positive activation event and a correct API result. Each enabled target in the pilot, diagnostic and confirmation met that requirement. Timed requests had tracing disabled. The 1 GiB diagnostic and controls support timing attribution. Confirmation used the separate 1 MiB diagnostic and the same controls. No confirmation result influenced the timing gate.",
            "",
        ]
    )
    rows = []
    for api in APIS:
        for arm in ENABLED:
            p = s["confirmation"][api + "_" + arm]
            rows.append(
                [
                    f"{NAMES[api]} · {LABELS[arm]}",
                    p["diagnostic_unit"],
                    s["timed_attribution"][api + "_" + arm]["diagnostic_unit"],
                    p["assigned"],
                    len(p["direct"]),
                    ", ".join(map(str, p["direct"])),
                ]
            )
    md(
        out,
        [
            "Enabled cell",
            "1 MiB unit",
            "1 GiB unit",
            "Fresh launches",
            "Direct matches",
            "Confirmation units",
        ],
        rows,
    )


def accounting(s, out):
    out.extend(
        [
            "## Where the bytes went",
            "",
            "The traced searches used a common compressed column of 179,616 ranks. Each of the eight rows below represents one diagnostic per interface. Both interfaces reported the same charges. The pilot and confirmations reproduced the corresponding 1 MiB charges. Capacities are inferred from paid bytes. An interval lists every capacity consistent with the evidence.",
            "",
        ]
    )
    rows = []
    for b in BUDGETS:
        peaks = {}
        for a in ENABLED:
            points = [
                p for p in s["physical"] if p["budget_mib"] == b and p["arm"] == a
            ]
            p = points[0]
            need(
                len(points) == (28 if b == 1 else 2)
                and all(
                    all(
                        q[k] == p[k]
                        for k in (
                            "sparse",
                            "component_peak",
                            "stack_bytes",
                            "scc_bytes",
                        )
                    )
                    for q in points
                ),
                "charge reproducibility",
            )
            w = p["sparse"]
            cap = f"{w['capacity_min']:,}"
            if w["capacity_min"] != w["capacity_max"]:
                cap += f"–{w['capacity_max']:,}"
            peaks[a] = p["component_peak"]
            rows.append(
                [
                    f"{b:,} MiB · {LABELS[a]}",
                    cap,
                    f"{w['paid_slot_count']:,}",
                    f"{w['fixed_bytes']:,}",
                    f"{p['stack_bytes']:,}",
                    f"{p['scc_bytes']:,}",
                    f"{p['component_peak']:,}",
                    f"{1 - peaks[a] / peaks['paged']:.2%}"
                    if a == "age_minima"
                    else "—",
                ]
            )
    md(
        out,
        [
            "Allowance · strategy",
            "Slot capacity",
            "Paid slots",
            "Fixed",
            "Stack",
            "Search",
            "Component peak",
            "Peak saved",
        ],
        rows,
    )
    out.extend(
        [
            "Search bytes combine fixed and stack charges. The ID column retained 409,424 bytes after a 410,448-byte construction peak. Materialization retained that column, one 22,816-byte bitmap hierarchy and 7,520 bytes of output, totaling 439,760 bytes. The peak is the largest of construction, retained IDs plus search, and materialization. Search determined every peak.",
            "",
            "The 56,860-byte fixed charge includes two 22,816-byte hierarchies and 2,807 four-byte bucket pointers. Both designs paid for one 512-entry page. A higher allowance increased the capacity of the stack and the size of its metadata even though occupancy remained the same. None of the 34 pairs saved component bytes.",
            "",
            "### Traversal counters",
            "",
        ]
    )
    fields = ("count_seeks", "fill_seeks", "edge_seeks", "order_seeks", "total_seeks")
    rows = []
    for arm in ENABLED:
        points = [p for p in s["physical"] if p["arm"] == arm]

        def profile(p):
            return tuple(p[k] for k in fields) + tuple(
                p["sparse"][k] for k in ("active_peak", "depth_peak", "bucket_peak")
            )

        need(len(set(map(profile, points))) == 1, "profile changes")
        rows.append([LABELS[arm], len(points), *(f"{v:,}" for v in profile(points[0]))])
    md(
        out,
        [
            "Strategy",
            "Traces",
            "Count",
            "Fill",
            "Edge",
            "Order",
            "All seeks",
            "Active peak",
            "Depth",
            "Bucket steps",
        ],
        rows,
    )
    out.extend(
        [
            "Age minima saved exactly **374 edge seeks** per traced pair, or **0.0521%** of Paged edge seeks and **0.0290%** of all its seeks. The other three seek counts matched. These are calls to ordered storage probes. No counter tallies the ranks skipped, physical disk reads or time spent inside a probe.",
            "",
            "The maximum recorded bucket walk took four steps on either strategy. For P edge seeks over n candidates, Paged examines at most P chains. Age minima may inspect up to two boundary chains when advancing, with at most P advances followed by a seek and n final advances. A seek overshoot can require an additional single-chain lookup. The conservative bound is therefore 3P + 2n chains. Multiplying by four bounds linked entries examined by **2,870,392** for Paged and **10,043,616** for Age minima. These are upper bounds. They omit hierarchy maintenance and cannot establish an increase in actual comparisons.",
            "",
            "For scale, if every edge seek cost the same and removing 374 seeks were the only change, even assigning all elapsed time to those seeks would save at most 0.0521%. This conditional calculation cannot predict latency. Skipped probes may differ in cost, the index adds other work, and timing services had tracing disabled.",
            "",
        ]
    )


def memory(s, out):
    out.extend(
        [
            "## Process and cgroup peaks",
            "",
            "Each timed worker supplied two requests and one process peak. The table uses one measurement per worker. The ordinary arms remain in the table even though they reached the query memory limit. Values are empirical nearest-rank medians and maxima across eight workers.",
            "",
        ]
    )
    rows = []
    for r in sorted(
        (m for m in s["memory"] if m["phase"] == "timed"),
        key=lambda x: (x["api"], x["arm"]),
    ):
        rows.append(
            [
                f"{NAMES[r['api']]} · {LABELS[r['arm']]}",
                *[
                    f"{r[k][metric]:,}"
                    for k in ("peak_rss_kib", "cgroup_peak_bytes")
                    for metric in ("p50", "maximum")
                ],
            ]
        )
    md(
        out,
        [
            "1 GiB cell",
            "RSS p50 KiB",
            "RSS max KiB",
            "Cgroup p50 bytes",
            "Cgroup max bytes",
        ],
        rows,
    )
    out.extend(
        [
            "The next table takes **Age minima minus Paged** in each matched block before aggregating. Paired medians can differ from a difference of arm medians. The signed changes include allocator, process and kernel effects beyond the operator charges.",
            "",
        ]
    )
    rows = []
    for phase in ("timed", "confirm"):
        for api in APIS:
            pairs = [
                r for r in s["service_pairs"] if r["phase"] == phase and r["api"] == api
            ]
            values = []
            for field in ("rss_delta_kib", "cgroup_delta_bytes"):
                xs = [r[field] for r in pairs]
                values.extend(
                    [sum(x < 0 for x in xs), f"{pct(xs)['p50']:+,}", f"{max(xs):+,}"]
                )
            rows.append([phase + " · " + NAMES[api], len(pairs), *values])
    md(
        out,
        [
            "Cohort",
            "Pairs",
            "Lower RSS",
            "RSS p50 Δ KiB",
            "RSS max Δ KiB",
            "Lower cgroup",
            "Cgroup p50 Δ bytes",
            "Cgroup max Δ bytes",
        ],
        rows,
    )
    paired = [r for r in s["service_pairs"] if r["phase"] in ("timed", "confirm")]
    agree = sum(
        all(r["delta_" + k] == 0 for k in ("inblock", "major_faults", "resident_pages"))
        for r in paired
    )
    out.extend(
        [
            f"In {agree} of {len(paired)} timed and confirmation pairs, the two services recorded identical filesystem input counts, major page faults and source pages resident after use. The measurements span entire worker lifetimes. Minor faults and CPU time vary, and the counters do not identify which allocations explain the RSS differences.",
            "",
        ]
    )
    out.extend(
        [
            "### Service CPU time",
            "",
            "This retrospective check uses signed per-worker CPU deltas in microseconds. Each worker includes startup and readiness, its entire response sequence and shutdown. A timed worker covers both passes. A confirmation worker includes trace collection. These measurements cannot assign CPU time to the new index.",
            "",
        ]
    )
    cpu = []
    for phase in ("timed", "confirm"):
        for api in APIS:
            services = [r for r in paired if (r["phase"], r["api"]) == (phase, api)]
            user = [r["delta_user_us"] for r in services]
            system = [r["delta_system_us"] for r in services]
            total = [u + t for u, t in zip(user, system, strict=True)]
            cpu.append(
                [
                    phase + " · " + NAMES[api],
                    len(services),
                    sum(t > 0 for t in user),
                    sum(t > 0 for t in total),
                    *(f"{pct(series)['p50']:+,}" for series in (user, system, total)),
                ]
            )
    md(
        out,
        [
            "Cohort",
            "Pairs",
            "Higher user",
            "Higher total",
            "User p50 Δ",
            "System p50 Δ",
            "Total p50 Δ",
        ],
        cpu,
    )
    out.extend(
        [
            "The [service ledger](service-pairs.tsv) includes the pilot and diagnostic. Both pilot RSS values increased with Age minima, while cgroup peaks moved in opposite directions across interfaces. No pilot observation contributes to the timing or confirmation results.",
            "",
        ]
    )


def timing(s, out):
    out.extend(
        [
            "## Latency at 1 GiB",
            "",
            "All enabled cells completed eight of eight assignments. The serial rate divides eight correct requests by the sum of their elapsed seconds. For n = 8, empirical nearest-rank p50 is the fourth ordered value and p95 and p99 are both the maximum. A first request follows readiness and a repeat uses that same process. Passes and clocks stay separate.",
            "",
        ]
    )
    for api in APIS:
        out.extend(["### " + NAMES[api], ""])
        rows = []
        for clock in ("native_ns", "wall_ns"):
            for c in s["cells"]:
                if c["api"] == api and clock in c:
                    z = c[clock]
                    rows.append(
                        [
                            f"{clock[:-3]} · {c['sample']} · {LABELS[c['arm']]}",
                            ms(z["p50"]),
                            ms(z["maximum"]),
                            f"{z['serial_qps']:.4f}",
                        ]
                    )
        md(
            out,
            ["Clock · pass · arm", "p50 ms", "p95 = p99 ms", "Serial requests/s"],
            rows,
        )
        rows = []
        for p in s["pairs"]:
            if p["api"] == api:
                rows.append(
                    [
                        p["field"][:-3] + " · " + p["sample"],
                        f"{p['geometric_ratio']:.5f}",
                        f"{p['sum_ratio']:.5f}",
                        p["faster"],
                        p["ties"],
                        p["slower"],
                        ", ".join(map(str, p["slower_blocks"])),
                        f"{p['worst_ratio']:.5f} ({p['worst_block']})",
                    ]
                )
        out.extend(
            [
                "Each ratio divides Age minima time by Paged time in the same block, interface and pass. Values above one are slower. GM is the geometric mean of time ratios. Sum divides total elapsed times.",
                "",
            ]
        )
        md(
            out,
            [
                "Clock · pass",
                "GM",
                "Sum",
                "Faster",
                "Tied",
                "Slower",
                "Slower blocks",
                "Worst (block)",
            ],
            rows,
        )
    out.extend(
        [
            "### Sensitivity to block and order",
            "",
            "These descriptive checks were added during replay. The first range drops one block at a time. The second drops a row and its reverse together, omitting blocks 1 and 2, 3 and 4, 5 and 6, or 7 and 8. This retains three blocks of each relative arm order, with fewer observations. The order split uses four blocks with Age minima earlier in the row and four with it later. The subsets also differ in sequence and predecessors. They cannot isolate a causal order effect.",
            "",
        ]
    )
    rows = []
    for p in s["pairs"]:
        rows.append(
            [
                f"{NAMES[p['api']]} · {p['sample']} · {p['field'][:-3]}",
                f"{p['omit_min']:.5f}–{p['omit_max']:.5f}",
                f"{min(p['omit_mirrors']):.5f}–{max(p['omit_mirrors']):.5f}",
                f"{p['earlier']:.5f}",
                f"{p['later']:.5f}",
            ]
        )
    md(
        out,
        [
            "Interface · pass · clock",
            "Omit one GM",
            "Omit mirrors GM",
            "Earlier GM",
            "Later GM",
        ],
        rows,
    )
    out.extend(
        [
            "Rust first and HTTP repeat change direction under single-block omission. Rust repeat and HTTP first stay slower under every such omission. When dropping a row and its reverse, only Rust first changes direction. The worst native Rust repeat took 11.44% longer in block 1. On HTTP repeat, block 5 favored Age minima by 10.64%, but six other blocks favored Paged. See [all block ratios](pairs.tsv) and [negative pairs](losses.tsv).",
            "",
            "### Time to memory limit",
            "",
            "Both selector-off controls failed all eight trials per interface and pass. Native refusal durations are reported independently of correct-answer latency. [The full failure table](time-to-limit.tsv) includes the wall clock.",
            "",
        ]
    )
    md(
        out,
        ["Interface · pass · control", "Failures", "Min ms", "p50 ms", "Max ms"],
        [
            [
                f"{NAMES[c['api']]} · {c['sample']} · {LABELS[c['arm']]}",
                c["native_ns"]["n"],
                *[ms(c["native_ns"][k]) for k in ("minimum", "p50", "maximum")],
            ]
            for c in s["limits"]
        ],
    )
    out.extend(
        [
            "The sample covers a single selected query on one graph and boot. The revised search reduced probe calls slightly without lowering the measured component peak. They do not establish a population tail, a general speedup or a latency comparison to a successful ordinary plan.",
            "",
        ]
    )


def results(s):
    out = []
    for part in (census, accounting, memory, timing):
        part(s, out)
    return "\n".join(out).encode("utf-8")
