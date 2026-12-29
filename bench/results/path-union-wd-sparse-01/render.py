"""Render the complete numerical report from verified observations."""

from checks import APIS, ARMS, BUDGETS, LABELS, MIB, PASSES, PHASES, need

NAMES = {"rust": "Embedded Rust", "http": "Loopback HTTP"}


def md(out, head, rows):
    out.append("| " + " | ".join(head) + " |")
    out.append("|---|" + "---:|" * (len(head) - 1))
    for row in rows:
        need(len(row) == len(head), "table dimensions")
        out.append("| " + " | ".join(map(str, row)) + " |")
    out.append("")


def number(x):
    return "—" if x is None else f"{x:,}"


def ms(ns):
    return f"{ns / 1e6:,.1f}"


def diagnostic(s, arm, budget):
    a, b = [
        x
        for x in s["physical"]
        if x["phase"] == "diagnostic" and x["arm"] == arm and x["budget_mib"] == budget
    ]
    need(
        a["api"] != b["api"]
        and all(a[k] == b[k] for k in a if k not in ("api", "unit")),
        "interface disagreement",
    )
    return a


def accounting(s, out):
    out.extend(
        [
            "## What fits at each allowance?",
            "",
            "Both interfaces reported the same internal counters in each paired diagnostic. "
            "Raw retains 8-byte identifiers. Dense and Sparse use blocks of up to 129 identifiers. "
            "Dense uses direct rank membership, as does Raw. Sparse keeps the inverse for active vertices only.",
            "",
            "Below, IDs are retained bytes, SCC is the paid workspace for strongly connected components, "
            "and search is their sum when a workspace was charged. A prefix counts candidates visited before refusal. "
            "Raw has no measured component peak. An absent subtotal gives no evidence of a free traversal.",
            "",
        ]
    )
    rows = []
    for arm in ARMS[1:]:
        for b in BUDGETS:
            a = diagnostic(s, arm, b)
            rows.append(
                [
                    LABELS[arm],
                    f"{b:,}",
                    a["decision"],
                    a["domain"],
                    number(a["candidates"]),
                    *[
                        number(a[k])
                        for k in (
                            "id_bytes",
                            "scc_bytes",
                            "subtotal",
                            "component_peak",
                            "total_seeks",
                        )
                    ],
                ]
            )
    md(
        out,
        [
            "Strategy",
            "MiB",
            "Admission",
            "Domain",
            "Candidates",
            "IDs B",
            "SCC B",
            "Search B",
            "Peak B",
            "Seeks",
        ],
        rows,
    )
    out.extend(
        [
            "At 1 MiB Dense finished the column and declined before charging the search. Its 409,424 bytes of IDs "
            "plus 718,464 bytes of direct rank state and a 22,816-byte hierarchy would require 1,150,704 bytes before the stack. "
            "The reported 410,448-byte peak reflects column construction. Comparing this partial peak with the completed sparse search as a win for Dense would be misleading.",
            "",
            "At 2 MiB Dense allocated a 2,560-byte stack. At 4 MiB and above it paid 2,873,856 stack bytes. "
            "Sparse paid for all 65,535 slots at 2 MiB and above. Consequently the measured peak for Sparse "
            "was **19.50% higher at 2 MiB** and **65.76% lower at 1 GiB** versus Dense. "
            "Admission can improve even when reserving extra space costs more at an intermediate allowance.",
            "",
            "Every accepted target probe reported 570,131 fill seeks, 717,598 edge seeks and 235 ordering seeks, "
            "for 1,287,964 total index seeks. They count calls, including memory hits. They exclude subsequent fallback "
            "work after a decline. The [probe ledger](accounting.tsv) separates all four seek categories, including "
            "the preliminary counting work seen on the two refused Raw settings.",
            "",
            "### Why the 1 MiB search completed",
            "",
            "The 179,616 ranks occupy 2,807 groups of 64. Each three-level bitmap costs "
            "8 × (2,807 + 44 + 1) = 22,816 bytes. Two bitmaps and the 2,807 two-byte bucket heads "
            "cost 51,246 bytes. Each paid slot adds a four-byte rank with a self-loop flag, a two-byte predecessor "
            "and an eight-byte traversal frame. The absent predecessor sentinel leaves 65,535 addressable slots.",
            "",
        ]
    )
    rows = []
    for b in BUDGETS:
        a = diagnostic(s, "sparse", b)
        z = a["sparse"]
        rows.append(
            [
                f"{b:,}",
                number(z["slots"]),
                number(z["active_peak"]),
                number(z["depth_peak"]),
                number(z["bucket_peak"]),
                number(z["unused_slots"]),
                number(a["stack_bytes"]),
                number(a["component_peak"]),
            ]
        )
    md(
        out,
        [
            "MiB",
            "Paid slots",
            "Active peak",
            "Depth peak",
            "Longest lookup",
            "Unused slots",
            "Stack B",
            "Peak B",
        ],
        rows,
    )
    out.extend(
        [
            "At 1 MiB the search paid 51,246 + 14 × 41,976 = 638,910 bytes. With the retained column "
            "the subtotal was 1,048,334 bytes. At most 75 active slots were simultaneously occupied. "
            "Depth alone would have undercounted unresolved vertices because the traversal can return from a branch while "
            "some of its vertices still await component closure.",
            "",
            "The 242-byte difference from the allowance includes other outstanding query charges. "
            "If the allocator took the largest fitting multiple of 14 under the same ledger, those charges at slot selection "
            "were between 229 and 242 bytes. This range says nothing about untracked allocations or process headroom.",
            "",
            "The peak equals the maximum of column construction, search and materialization. Only one bitmap survives "
            "into materialization, together with 409,424 retained ID bytes and 7,520 output bytes. "
            "Summing all three stages would count nonoverlapping reservations together.",
            "",
            "The longest observed inverse lookup examined four entries. Four times the edge-seek count bounds "
            "the number of bucket comparisons by 2,870,392. The product is an upper bound. No total comparison counter "
            "was observed. The [sparse table](sparse.tsv) also gives a sufficient full-run depth equal to paid slots "
            "minus 235. Unresolved off-path ranks have a return to an earlier active vertex, so their count "
            "cannot exceed the number of positive answers. A prefix of the traversal cannot certify its eventual peak.",
            "",
        ]
    )


def timings(s, out):
    out.extend(
        [
            "## Timed requests at 1 GiB",
            "",
            "Milliseconds on the native clocks. With 16 values, nearest-rank p50 selects the eighth sorted observation. "
            "Both p95 and p99 select the largest observation. Serial QPS divides 16 by the sum of their durations in seconds. "
            "A dash means that at least one required answer was unavailable. The [latency table](latency.tsv) also reports wall times.",
            "",
        ]
    )
    cells = {(c["api"], c["arm"], c["sample"]): c for c in s["cells"]}
    for api in APIS:
        out.extend(
            [
                "### " + NAMES[api],
                "",
                f"![{NAMES[api]} first and repeat requests with paired changes]({api}.svg)",
                "",
            ]
        )
        rows = []
        for arm in ARMS:
            row = [LABELS[arm]]
            for part in PASSES:
                c = cells[api, arm, part]
                row.append(f"{c['correct']}/16")
                if "native_ns" in c:
                    t = c["native_ns"]
                    row.extend(
                        [ms(t["p50"]), ms(t["maximum"]), f"{t['serial_qps']:.3f}"]
                    )
                else:
                    row.extend(["—"] * 3)
            rows.append(row)
        md(
            out,
            [
                "Strategy",
                "First",
                "p50",
                "p95 = p99",
                "QPS",
                "Repeat",
                "p50",
                "p95 = p99",
                "QPS",
            ],
            rows,
        )
    out.extend(
        [
            "### Regressions and sensitivity",
            "",
            "Each row pairs calls with the same interface, pass and block. Above one means slower. "
            "The leave-one-out range gives the smallest and largest geometric means obtained by dropping each block in turn. "
            "This is a descriptive influence check. Every original result remains in the registered comparison.",
            "",
        ]
    )
    rows = []
    for r in s["pairs"]:
        if r["field"] != "native_ns":
            continue
        rows.append(
            [
                f"{LABELS[r['arm']]} / {LABELS[r['denominator']]}",
                NAMES[r["api"]],
                r["sample"],
                f"{r['geometric_ratio']:.4f}",
                f"{r['sum_ratio']:.4f}",
                r["slower"],
                f"{r['worst_ratio']:.4f} ({r['worst_block']})",
                f"{r['omit_min']:.4f}–{r['omit_max']:.4f}",
            ]
        )
    md(
        out,
        [
            "Relative time",
            "API",
            "Pass",
            "Geometric mean",
            "Ratio of sums",
            "Slower / 16",
            "Worst (block)",
            "Leave one out",
        ],
        rows,
    )
    out.extend(
        [
            "The most adverse Sparse / Dense repeat on embedded Rust occurred in block 7. Sparse took "
            f"{ms(cells['rust', 'sparse', 'repeat']['native_ns']['blocks'][6])} ms and Dense took "
            f"{ms(cells['rust', 'dense', 'repeat']['native_ns']['blocks'][6])} ms. "
            "The full-sample geometric mean favored Sparse on this pass. On the first Rust call, Sparse lost in "
            "11 of 16 blocks and had the larger maximum. On HTTP repeats it lost in five blocks, with the worst loss "
            "in block 11. With this sample size these maxima do not establish a population tail or distributional shape.",
            "",
            "[Every paired ratio](pairs.tsv) · [Every slower observation](losses.tsv) · [All requests](data/calls.tsv)",
            "",
            "### Time to memory refusal",
            "",
            "All 64 timed Off calls reached the query allowance. These are durations to failure in milliseconds. "
            "They are excluded from successful-answer rates, percentiles and paired ratios. No timed comparison to "
            "a successful Off request or to an unpatched build exists.",
            "",
        ]
    )
    md(
        out,
        ["API", "Pass", "Refusals", "Minimum", "p50", "Maximum"],
        [
            [
                NAMES[c["api"]],
                c["sample"],
                c["native_ns"]["n"],
                *[ms(c["native_ns"][k]) for k in ("minimum", "p50", "maximum")],
            ]
            for c in s["limits"]
        ],
    )
    out.extend(
        [
            "[Time to refusal on both clocks](time-to-limit.tsv)",
            "",
            "## Process and group memory",
            "",
            "Worker peak RSS includes startup and both timed queries. The cgroup peak additionally covers the collector "
            "and charged file cache. Values below are in MiB, shown as nearest-rank p50 and maximum across workers. "
            "Per arm and API there are 16 timed workers or 12 fresh confirmation workers. The latter made one traced call each.",
            "",
        ]
    )
    rows = []
    for phase, arm in [("timed", x) for x in ARMS] + [("confirm", "sparse")]:
        row = [phase, LABELS[arm]]
        for api in APIS:
            m = next(
                r
                for r in s["memory"]
                if (r["phase"], r["arm"], r["api"]) == (phase, arm, api)
            )
            for key, scale in (("peak_rss_kib", 1024), ("cgroup_peak_bytes", MIB)):
                row.append(
                    f"{m[key]['p50'] / scale:,.2f} / {m[key]['maximum'] / scale:,.2f}"
                )
        rows.append(row)
    md(
        out,
        ["Phase", "Strategy", "Rust RSS", "Rust group", "HTTP RSS", "HTTP group"],
        rows,
    )
    out.extend(
        [
            "In matched timed blocks, peak RSS was higher for Sparse than Dense in all 16 Rust pairs and all 16 "
            "HTTP pairs. The nearest-rank p50 of the **paired** differences was "
            f"{s['paired_rss']['rust']['median_delta_kib'] / 1024:.2f} MiB in Rust and "
            f"{s['paired_rss']['http']['median_delta_kib'] / 1024:.2f} MiB in HTTP. "
            "The lower high-budget component charge did not translate into lower process peaks. These counters do not identify the reason.",
            "",
            "[All worker observations](data/workers.tsv) · [Grouped resource summaries](resources.tsv)",
            "",
        ]
    )


def results(s):
    out = [
        "# Sparse membership on one positive-return query",
        "",
        "## Complete request accounting",
        "",
    ]
    rows = []
    for key in PHASES:
        p = s["phases"][key]
        rows.append(
            [
                key,
                *[
                    p[name]
                    for name in (
                        "workers",
                        "assigned",
                        "matches",
                        "memory_limits",
                        "accepted",
                        "declined",
                        "blocked",
                        "audit_exit",
                    )
                ],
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
            "Accepted",
            "Declined",
            "Blocked",
            "Audit exit",
        ],
        rows,
    )
    out.extend(
        [
            "All 210 launches and 338 requests were accounted for. There were 260 typed matches and 78 query memory "
            "limits, including 39 HTTP 503 responses. The diagnostic included 24 single-relation controls. All matched, "
            "and none produced a union probe. The 14 diagnostic refusals were eight Off, four Raw and two Dense. "
            "All 64 timed refusals were Off. No mismatches, missing bodies for successful responses, timeouts, blocked slots or "
            "missing services were observed. Exit 3 records an adverse but auditable phase. All four acquisition exits were zero.",
            "",
            "Acceptance and decline count internal events only. No trace was requested during timing. "
            "Among 50 traced enabled target calls, 44 were accepted and matched and six declined and ended in memory limits. "
            "The 24 fresh Sparse confirmations used the 1 MiB setting. They were admitted independently by interface using "
            "the successful low-budget diagnosis, all three corresponding controls and consistent probe counts. "
            "Each API had 12 direct matches out of 12 assigned. Neither the pilot nor diagnosis counts toward that 12.",
            "",
        ]
    )
    accounting(s, out)
    timings(s, out)
    return "\n".join(out).encode("utf-8")
