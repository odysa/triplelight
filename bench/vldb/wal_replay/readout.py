"""Descriptive AB/BA pairs and operating points, subordinate to the historical gate."""
from statistics import median

if __package__:
    from .frozen import gates, lifecycle_receipt as receipt
else:
    from frozen import gates, lifecycle_receipt as receipt

ARMS = "AB"
WINDOWS = (("scan", "baseline"), ("wal", "baseline"), ("wal", "overlap"),
           ("compact", "baseline"), ("compact", "overlap"), ("reopen", "baseline"))


def pair(stage, block, a, b):
    row = dict(stage=stage, block=block, order="AB" if a["index"] < b["index"] else "BA")
    for label, process in zip(ARMS, (a, b), strict=True):
        receipt.same(process["label"], label, "reversed pair")
        for field in ("index", "baseline_completed", "overlap_completed",
                      "baseline_p99_ms", "overlap_p99_ms"):
            row[f"{label}_{field}"] = process[field]
        row[f"{label}_multiplier"] = process["overlap_p99_ms"] / process["baseline_p99_ms"]
    row.update(absolute_B_minus_A_ms=b["overlap_p99_ms"] - a["overlap_p99_ms"],
               absolute_B_over_A=b["overlap_p99_ms"] / a["overlap_p99_ms"],
               normalized_B_over_A=row["B_multiplier"] / row["A_multiplier"])
    return row


def comparisons(coverage, gate):
    """Compare the same processes in both units without changing the registration."""
    if not gate["eligible"]:
        receipt.same(gate["comparisons"], None, "ineligible comparisons")
        return None
    receipt.require(coverage["p99_eligible"] is True, "failed coverage gate")
    pairs, blocks, summaries = [], [], {}
    for stage in gates.ACTIVE:
        rows = [r for r in coverage["processes"] if r["stage"] == stage]
        n = coverage["settings"]["blocks"]
        receipt.same([r["index"] for r in rows], list(range(4 * n)), "missing process")
        receipt.same("".join(r["label"] for r in rows), "ABBA" * n, "bad pairing")
        receipt.require(all(r["enough_reads"] is True for r in rows), "short process")
        old = gate["comparisons"][stage + "_p99"]
        ratios = [r["overlap_p99_ms"] / r["baseline_p99_ms"] for r in rows]
        receipt.same(ratios, old["process_ratios"], "normalized process p99")
        for block in range(n):
            start = block * 4
            a0, b1, b2, a3 = rows[start:start+4]
            left, right = pair(stage, block, a0, b1), pair(stage, block, a3, b2)
            pairs.extend([left, right])
            absolute_a = median([a0["overlap_p99_ms"], a3["overlap_p99_ms"]])
            absolute_b = median([b1["overlap_p99_ms"], b2["overlap_p99_ms"]])
            a = median([left["A_multiplier"], right["A_multiplier"]])
            b = median([left["B_multiplier"], right["B_multiplier"]])
            receipt.same(old["blocks"][block], dict(A=a, B=b, B_over_A=b/a, block=block),
                         "normalized block p99")
            blocks.append(dict(stage=stage, block=block, A_overlap_p99_ms=absolute_a,
                               B_overlap_p99_ms=absolute_b,
                               absolute_B_minus_A_ms=absolute_b - absolute_a,
                               absolute_B_over_A=absolute_b / absolute_a,
                               A_multiplier=a, B_multiplier=b, normalized_B_over_A=b / a))
        current = blocks[-n:]
        normalized = median(r["normalized_B_over_A"] for r in current)
        receipt.same(normalized, old["median_block_B_over_A"], "normalized registration")
        summaries[stage] = dict(
            absolute_median_block_B_over_A=median(r["absolute_B_over_A"] for r in current),
            normalized_median_block_B_over_A=normalized,
        )
    return dict(pairs=pairs, blocks=blocks, summary=summaries)


def operating_points(report):
    result = []
    for stage, window in WINDOWS:
        for arm in ARMS:
            rows = [t["stages"][stage]["windows"][window]
                    for t in report["trials"] if t["label"] == arm]
            values = {p: median(r[p] for r in rows) for p in ("p50_ms", "p95_ms", "p99_ms")}
            result.append(dict(stage=stage, window=window, arm=arm, processes=len(rows),
                               completed=sum(r["Completed"] for r in rows), **values))
    return result


def build_and_space(trial):
    build = trial["build"]
    values = {k: build[k] for k in ("peak_sampled_allocated_bytes", "peak_rss_bytes", "wall_s",
                                    "triples_per_s", "space_samples", "sample_space_ms")}
    space = trial["space"]
    initial = space["build"]
    row = dict(index=trial["index"], label=trial["label"], **values,
               initial_bytes_per_triple=initial["bytes_per_triple"],
               initial_spo_bytes=initial["files"]["base-0/spo"])
    for name in gates.STEPS:
        for unit in ("logical_bytes", "allocated_bytes"):
            row[f"store_after_{name}_{unit}"] = space[name][unit] if name in space else None
    row["wal_file_after_wal_bytes"] = space.get("wal", {}).get("files", {}).get("wal.log")
    return row


def outcomes(report):
    """Each sample belongs to exactly one of three disjoint call classes."""
    stages = [stage for trial in report["trials"] for stage in trial["stages"].values()]
    rows = [stage["windows"] for stage in stages]
    calls = {group: {k: sum(w[group][k] for w in rows) for k in gates.COUNTS}
             for group in ("foreground", "audit", "background")}
    total = receipt.counts(r["status"] for s in stages for r in s["samples"])
    receipt.same({k: sum(t[k] for t in calls.values()) for k in gates.COUNTS}, total,
                 "overlapping call classes")
    active = {name: [t["stages"][name] for t in report["trials"] if name in t["stages"]]
              for name in gates.ACTIVE}
    return dict(trials=report["outcomes"], stages=receipt.counts(s["status"] for s in stages),
                not_started=len(receipt.STAGES) * len(report["trials"]) - len(stages),
                calls=calls, all_calls=total,
                by_arm={k: arm["outcomes"] for k, arm in report["by_arm"].items()},
                overlaps={name: [s["windows"]["overlap"]["Completed"] for s in observations]
                          for name, observations in active.items()},
                no_intersection={name: sum(s["windows"]["concurrent_without_overlap"]["attempts"]
                                           for s in observations)
                                 for name, observations in active.items()})
