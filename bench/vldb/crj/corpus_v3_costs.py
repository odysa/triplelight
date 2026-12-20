"""Exact price intervals for an observed policy family, independent of the prefix oracle."""
from collections import Counter
from posting_envelope import PRICES, envelope, tuning

from corpus_cohort import SHAPE

SHARED = ("memo", "union", "seal", "weighted1", "weighted4", "weighted16")


def shape(rows):
    return [[b[k] for k in SHAPE] for b in rows]


def matching(row, observer):
    if row["status"] != "ok":
        return row["status"]
    batches = row["batches"]
    if any(b["fallback"] for b in batches):
        return "fallback"
    if shape(batches) != shape(observer["observations"][row["id"]]):
        return "shape"
    if sum(b["eligible"] for b in batches) != 1:
        return "multiplicity"
    return None


def compare(groups, observer):
    """Avoid imputing a physical cost to traversals which did not use the shared posting meter."""
    observed, totals, excluded = {}, {}, {}
    for arm, rows in groups.items():
        if arm in ("main", "disabled"):
            continue
        selected = {}
        for row in rows:
            failure = matching(row, observer)
            if failure:
                excluded.setdefault(arm, {})[row["id"]] = failure
                continue
            selected[row["id"]] = next(b for b in row["batches"] if b["eligible"])
        # Per-arm sums only. Any comparison below intersects the exact inputs.
        metrics = Counter()
        for b in selected.values():
            for k in ("events", "edges", "items", "edge_items", "reused", "reused_edges", "rounds", "seeks",
                      "deferred", "repaid", "sealed", "dual", "funded"):
                if k in b:
                    metrics[k] += b[k]
            if "alpha" in b:
                metrics["delivery_and_miss_cost"] += b["events"] + b["alpha"] * b["items"]
                metrics["unused_dual_budget"] += 2 * b["dual"] - b["events"] - b["alpha"] * b["funded"]
        totals[arm] = dict(selected=list(selected), work=metrics)
        observed[arm] = selected

    profiles = {}
    keys = [r["id"] for r in groups["main"]]
    for side in ("paired", "meeting"):
        arms = [f"{name}-{side}" for name in SHARED]
        eligible = [k for k in keys if all(k in observed[a] for a in arms)]
        queries = {k: {a: [observed[a][k]["events"], observed[a][k]["items"]] for a in arms} for k in eligible}
        profiles[side] = dict(excluded=[k for k in keys if k not in eligible], profile=envelope(queries),
                              tuning=tuning(queries, side))
    return dict(totals=totals, excluded=excluded, comparisons=profiles)
