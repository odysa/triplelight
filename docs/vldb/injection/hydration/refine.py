"""Refine earlier interval accounting with impossible hits and surviving positive seeds."""
from collections import Counter
from math import prod

from . import account, anchors
from ..factor_span import require


def rounded_total(number, count):
    """ceil(count * number^(1/count)) with integral comparisons only."""
    require(number > 0 and count > 0, "nonpositive factor")
    left, right = count - 1, count * number
    target = (count**count) * number
    while left + 1 < right:
        mid = (left + right) // 2
        if mid**count >= target:
            right = mid
        else:
            left = mid
    return right


def misses(costs, hits):
    """Charge all noncacheable or first-use occurrences, then allow any other anchor to hit."""
    fixed = sum(c for c, forced in costs if forced)
    uncertain = sorted((c for c, forced in costs if not forced), reverse=True)
    return fixed + sum(uncertain[hits:])


def proof(seed, head, known):
    """For positive retained components, return a floor and optional linear intercept."""
    direct = head.kind in {"DIRECT", "PLUS"}
    if seed.flat and len(seed.pattern.required) == 1:
        if head.kind == "DIRECT" or seed.mode == "ANCHORED":
            return account.lower(seed, known), 1 if direct else -1
    # Positive DIRECT or PLUS needs an actual edge, even when only a seed scan is certain.
    return (2 if direct else 0), None


def refine(row, seeds, hints, heads, first):
    saved, retained, intercepts = [], [], []
    metrics = row["metrics"]
    hits = metrics["hits"]
    total = metrics["searches"] + metrics["visits"]
    required = sum(n is None for n in hints)
    residual = row["rows"] // prod(x for x in hints if x is not None)
    require(metrics["writes"] >= sum(first), "missing cold writes")
    for seed, n, head, fresh in zip(seeds, hints, heads, first, strict=True):
        guaranteed = not head.key or fresh
        if n is not None:
            saved.append((account.lower(seed, n), guaranteed))
        else:
            lower, intercept = proof(seed, head, residual if required == 1 else 1)
            retained.append((lower, guaranteed))
            if intercept is not None and (guaranteed or not hits):
                intercepts.append(intercept)
    lo = misses(saved, hits)
    deductions = misses(retained, hits)
    if required > 1 and len(intercepts) == required:
        deductions = max(deductions, rounded_total(residual, required) + sum(intercepts))
    upper = total - deductions
    if not required:
        lo = total
    initial = account.interval(seeds, hints, metrics)
    require(initial[0] <= lo <= upper <= initial[1], "inconsistent strengthened interval")
    return dict(lower=lo, upper=upper, cold_gain=lo - initial[0], kept_gain=initial[1] - upper,
                cold=sum(first), retained=len(retained))


def study(forms, earlier, record, plans, attempts, roots, comparison, *, score=refine, gains=("cold_gain", "kept_gain")):
    seen = set()
    events, totals = {}, Counter()
    for row, method, forecast, hints in account.forecasts(forms, earlier, record, plans, attempts):
        key = row["key"]
        fresh = anchors.first(roots[key], seen)
        if row["status"] != "count" or method == "control":
            continue
        if not row["rows"] or not any(hints):
            continue
        stage = "full" if all(hints) else "earlier_partial" if forecast is not None else "new_partial"
        verified = score(row, plans[key], hints, roots[key], fresh)
        account.claim(plans[key], hints, row)
        events.setdefault(stage, Counter()).update(verified, queries=1)
        totals.update(verified, queries=1)
    require(events.keys() == comparison["scopes"].keys(), "different claims")
    for name, costs in comparison["scopes"].items():
        new = events[name]
        require(new["queries"] == costs["queries"] and new["lower"] - new[gains[0]] == costs["lower"]
                and new["upper"] + new[gains[1]] == costs["upper"], "different scope")
    initial = comparison["totals"]["original"]
    totals.update(original=initial, remaining_lower=initial-totals["upper"], remaining_upper=initial-totals["lower"])
    return dict(scopes=events, totals=totals)
