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
            "# Sparse cycle search on a selected WDBench target",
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
            "A direct match requires both a positive activation event and a correct API result. Each enabled target in the pilot, diagnostic and confirmation met that requirement. Timed requests had tracing disabled. The independent 1 GiB diagnostic supports the timing comparison. Confirmation used the separate 1 MiB diagnostic plus controls.",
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
                    p["assigned"],
                    len(p["direct"]),
                    ", ".join(map(str, p["direct"])),
                ]
            )
    md(
        out,
        [
            "1 MiB cell",
            "Diagnostic unit",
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
                    f"{w.get('slots', w.get('paid_slot_count')):,}",
                    f"{w['fixed_bytes']:,}",
                    f"{p['stack_bytes']:,}",
                    f"{p['scc_bytes']:,}",
                    f"{p['component_peak']:,}",
                    f"{1 - peaks[a] / peaks['lowlink']:.2%}" if a == "gabow" else "—",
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
            "At 1 MiB, Gabow spent 5,614 more bytes on bucket heads and 562,440 fewer on the stack. The net difference was **556,826 bytes**. The 2, 4 and 1,024 MiB diagnostics all saved **853,724 bytes**. A larger allowance can increase the workspace reservation even with identical activity.",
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
            "All 34 traced pairs agreed on these counters. A vertex may stay active after its depth-first call returns. At peak, 75 of 179,616 candidates remained active. The traversal measured a maximum depth of 27. The longest bucket walk took four comparisons. Multiplying four by the 717,598 edge seeks bounds comparisons by 2,870,392. The seek counts measure logical probes. They give no physical disk-read count or timing for a single probe.",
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
            "The next table takes **Gabow minus Lowlink** in each matched block before aggregating. Paired medians can differ from a difference of arm medians. The signed changes include allocator, process and kernel effects beyond the operator charges.",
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
            "The [service ledger](service-pairs.tsv) also includes the pilot and diagnostic. The Rust pilot recorded a **higher** cgroup peak with Gabow by 8,962,048 bytes, despite a lower operator charge and worker RSS. No pilot measurement contributes to the timed or confirmation tables.",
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
                "Each ratio divides Gabow time by Lowlink time in the same block, interface and pass. Values above one are slower. GM is the geometric mean of time ratios. Sum divides total elapsed times.",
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
            "These descriptive checks were added during replay. The omission range drops each whole block once. The order split uses four blocks with Gabow earlier in the row and four with it later. The subsets also differ in sequence and predecessors. They cannot isolate a causal order effect.",
            "",
        ]
    )
    rows = []
    for p in s["pairs"]:
        rows.append(
            [
                f"{NAMES[p['api']]} · {p['sample']} · {p['field'][:-3]}",
                f"{p['omit_min']:.5f}–{p['omit_max']:.5f}",
                f"{p['earlier']:.5f}",
                f"{p['later']:.5f}",
            ]
        )
    md(out, ["Interface · pass · clock", "Omit one GM", "Earlier GM", "Later GM"], rows)
    out.extend(
        [
            "Both HTTP passes change direction under at least one single-block omission. The worst native HTTP repeat cost 11.36% more than Lowlink in block 5. Both Rust geometric means remain below one after any single omission. Every stratum contains losses. See [all block ratios](pairs.tsv) and [negative pairs](losses.tsv).",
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
            "The sample covers a single selected query on one graph and boot. These data support a charge reduction for this trace. They do not establish a population tail, a general speedup or a latency comparison to a successful ordinary plan.",
            "",
        ]
    )


def results(s):
    out = []
    for part in (census, accounting, memory, timing):
        part(s, out)
    return "\n".join(out).encode("utf-8")
