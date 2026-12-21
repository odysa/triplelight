"""Identify changes outside the observer cohort forced by exact latency quantiles."""
from math import inf

from corpus_order import PERCENTILES
from corpus_pack import require


def rank(n, p):
    return (n * p + 99) // 100


def slots(observed):
    """Map target nearest ranks to singleton slots and all other slots to intervals."""
    ordered = sorted(observed)
    start, lo = 0, 0
    for end in sorted({rank(len(ordered), p) for p in PERCENTILES}):
        hi = ordered[end - 1]
        for _ in range(start + 1, end):
            yield lo, hi
        yield hi, hi
        start, lo = end, hi
    for _ in range(start, len(ordered)):
        yield lo, inf


def changes(outside, observed):
    """Two sharp, separate minima. No charge for any active clock."""
    free = len(observed) - len(outside)
    require(free >= 0 and observed, "invalid completion count")
    values = sorted(outside)
    costs = [0] + [inf] * free
    matched = cursor = 0
    for i, (lo, hi) in enumerate(slots(observed), 1):
        # Keep as many observations unchanged as possible. An earlier
        # unmatched value below the lower bound can never be kept later.
        while cursor < len(values) and values[cursor] < lo:
            cursor += 1
        if cursor < len(values) and values[cursor] <= hi:
            cursor += 1
            matched += 1

        # For total absolute displacement, sorted assignment is optimal.
        # After i slots with j skips, the last assigned value is i-j.
        # Descend so that the previous row's skip costs are still intact.
        for j in range(min(i, free), -1, -1):
            consumed = i - j
            take = inf
            if 0 < consumed <= len(values):
                x = values[consumed - 1]
                take = costs[j] + max(0, lo - x, x - hi)
            costs[j] = min(take, costs[j - 1] if j else inf)
    require(costs[-1] < inf, "no assignment")
    return dict(min_changed=len(values) - matched, min_displacement_ns=costs[-1])


def floor(outside, free):
    """All free positions at zero attain every lower endpoint simultaneously."""
    require(free >= 0 and (outside or free), "no clocks")
    ordered = sorted(outside)
    out = {}
    for p in PERCENTILES:
        index = rank(len(ordered) + free, p) - free
        out[f"p{p}_ns"] = ordered[index - 1] if index > 0 else 0
    return out


def compare(control, treatment, active, column):
    """Clock 1 describes typed completions. Clock 0 includes all failures."""
    require(control.keys() == treatment.keys() and set(active) <= control.keys(), "different cases")
    outside = []
    for key in control.keys() - set(active):
        a, b = control[key][column], treatment[key][column]
        require((a is None) == (b is None), "changed outside membership")
        if a is not None:
            outside.append(a)
    observed = [v[column] for v in treatment.values() if v[column] is not None]
    free = len(observed) - len(outside)
    return dict(
        outside=len(outside), free=free,
        floor_ns=floor(outside, free),
        all_active_complete_floor_ns=floor(outside, len(active)),
        **changes(outside, observed),
    )
