"""Render a compact, human-readable view. The JSON report keeps every cell."""
from decimal import Decimal
from lx_schema import CACHES, MODES, POLICIES
from lx_report import PAIRS


def value(number, unit=1):
    return "—" if number is None else f"{Decimal(number) / unit:.3f}"


def names(cases):
    return ", ".join(sorted(set(cases))) or "—"


def head(row):
    return ["", "| " + row + " |", "|" + "---|" * (1 + row.count("|"))]


def tr(*fields):
    return "| " + " | ".join(map(str, fields)) + " |"


def render(score):
    mismatch = score["reference"].get("mismatch", 0)
    rows = ["# WDBench direction rotations", "",
            f"{score['sessions']} fresh sessions. {score['verified']} of {score['attempted']} attempts "
            f"matched V3. {mismatch} typed mismatches. "
            f"{score['reference'].get('incomplete', 0)} incomplete attempts.", "",
            "Seven blocks of ten specialist queries per arm. Each new worker starts from a "
            "zero-page observation or follows its preceding cold session without eviction. "
            "No process stays alive across the two sessions. Verified queries per second use "
            "the sum of full monotonic session brackets, including worker restarts.", "",
            "Latency percentiles cover each arm’s V3 matches. IDS measures the embedded Rust "
            "ID visitor. HTTP measures a fresh loopback POST through body read. "
            "Worker peaks are cgroup high-water marks. They include charged file pages.", "",
            "Each speedup divides control time by candidate time over the listed common queries. "
            "All 49 policy-block observations for a query must match V3 in that stratum. "
            "The omission range drops one of the seven blocks at a time. It is descriptive. "
            "The last two columns list strict 1.5× regressions among pairwise matches. "
            "The JSON report includes wins over 1.5× and tags membership in the common cohort. "
            "A dash denotes an empty set or an undefined statistic."]
    if mismatch:
        rows.extend(["", "**Correctness gate failed.** Mismatched results remain in the denominator."])
    for mode in MODES:
        for temp in CACHES:
            s = score["strata"][mode + "." + temp]
            rows.extend(["", f"## {mode.upper()} {temp}", "",
                         "Common queries include " + names(s["common_cases"]) + "."
                         if s["common_cases"] else "No common queries."])
            rows.extend(head("Policy | Matched / 70 | Timeouts¹ | Restarts | Verified/s | "
                             "p50 ms | p95 ms | p99 ms | Max worker MiB"))
            for policy in POLICIES:
                arm = s["arms"][policy]
                timeout = sum(arm["statuses"].get(k, 0) for k in ("timeout", "client_timeout"))
                stats = arm["verified_primary"]
                percentiles = [value(stats[k], 10**6) for k in ("p50_ns", "p95_ns", "p99_ns")]
                rows.append(tr(policy, arm["verified"], timeout, arm["restarts"],
                               value(arm["verified_qps"]), *percentiles,
                               value(arm["max_worker_peak_bytes"], 1 << 20)))
            rows.extend(["", "¹ Includes engine and supervisor deadlines."])
            rows.extend(head("Candidate vs control | Speedups by block 0–6 | Geometric mean | Median | "
                             "W/T/L | Omit-one geometric mean | Slower in paired sum | Slower in any block"))
            for control, candidate in PAIRS:
                pair = s["paired"][candidate + "_vs_" + control]
                ratios = ", ".join(value(b["speedup"]) for b in pair["by_block"])
                stats = pair["seven_block_speedups"] or {}
                omit = stats.get("leave_one_block_out_geometric_mean")
                bounds = value(omit["low"]) + "–" + value(omit["high"]) if omit else "—"
                totals = names(q for q, r in pair["both_verified_by_case"].items()
                               if r["candidate_gt_1_5x"] == "slower")
                any_block = names(r["case"] for r in pair["individual_gt_1_5x"]
                                  if r["candidate"] == "slower")
                rows.append(tr(f"{candidate} vs {control}", ratios, value(stats.get("geometric_mean")),
                               value(stats.get("median")), "{wins}/{ties}/{losses}".format(**pair),
                               bounds, totals, any_block))
    rows.extend(["", "## Paired completion and typed agreement", "",
                 "Each row has 70 pairs. Left and right refer to the stated order. "
                 "A typed comparison requires two complete answers. Two equal wrong answers "
                 "can agree while both fail V3."])
    rows.extend(head("Left / right | Fixed | Policy | Both verified | Left only | Right only | "
                     "Neither | Agree | Disagree | Incomplete"))
    for axis, cells, label in (("cold_vs_repeat", MODES, "cold / repeat"),
                               ("ids_vs_http", CACHES, "ids / http")):
        for cell in cells:
            for policy in POLICIES:
                pair = score[axis][cell][policy]
                grades = pair["typed_pairs"]
                rows.append(tr(label, cell, policy, pair["both_verified"], pair["left_only"],
                               pair["right_only"], pair["neither"], grades.get("agree", 0),
                               grades.get("mismatch", 0), grades.get("incomplete", 0)))
    return "\n".join(rows) + "\n"
