"""Worst-case charges of saturation under the transient-head contract."""

from fractions import Fraction
from itertools import combinations_with_replacement

from .batch_cap import Capacity, pieces, unit
from .batch_cap_discrete import counts
from .validate import prove


def prices(h, k, d):
    if not 2 <= d <= h or k < 2:
        raise ValueError("boundary prices require k,d≥2 and d≤h")
    chi = pieces(h, d)
    u = h - 1 - (chi - 2) * d
    if chi == 2:
        return {"pairing": Fraction(2)}
    if u >= 3:
        return {"full": Fraction(chi * (k + 2), k + chi)}
    e = 3 - u
    return {
        "ordinary": Fraction((chi - 1) * (k + 2), k + chi - 1),
        "boundary": Fraction(chi * (k + 2) - e, k + chi),
        "coupled": Fraction((chi + 2) * (k + 2) - e + 1, 2 * k + chi + 2),
    }


def bounds(h, k, d):
    """Keep the earlier lower witness and improve only the upper price."""
    lower, old = unit(h, k, d)
    if min(k, d) < 2:
        prove(lower == old, "missing previous equality")
        return lower, old, old, {}, False

    solo = Fraction(h * (k + 1), k + h)
    floor = max(min(counts(h, k, d, first)) for first in range(1, min(3, h)))
    lower = max(lower, min(solo, floor))
    costs = prices(h, k, d)
    upper = min(solo, max(costs.values()))
    prove(lower <= upper <= old, "incompatible minimax prices")
    claim = False
    if "coupled" in costs:
        chi = pieces(h, d)
        e = 4 - h + (chi - 2) * d
        claim = k * k + e >= 2 * chi and costs["boundary"] >= costs["coupled"]
        if claim:
            prove(lower == upper == costs["boundary"], "claimed causal equality failed")
    return lower, old, upper, costs, claim


def intersections(cuts, start, end):
    return tuple((max(i, start), min(j, end)) for i, j in zip((0, *cuts), cuts) if i < end and j > start)


def verify(base, d):
    """All comparison intervals, including every feasible earlier or later one."""
    cuts = base.augment(d).greedy()
    chi = pieces(base.width, d)
    u = base.width - 1 - (chi - 2) * d
    spans = []
    targets = []
    for i in range(base.n):
        for j in range(i + 1, base.last(i) + 1):
            parts = intersections(cuts, i, j)
            prove(len(parts) <= chi, "overlap cap exceeded")
            spans.append((i, j, len(parts)))
            if len(parts) == chi:
                edges = parts[0], parts[-1]
                singles = sum(hi == lo + 1 for lo, hi in edges)
                prove(singles >= 3 - u, "lost singleton boundary")
                targets.append((i, j, singles))

    left = right = 0
    for start, end, _ in targets:
        for lo, hi, b in spans:
            if hi <= start:
                prove(b <= 2, "earlier sufficient capacity")
                left += 1
            elif lo >= end:
                prove(hi - lo == 1, "later comparator not scalar")
                right += 1
    return cuts, len(spans), targets, left, right


def profiles():
    for n in range(1, 9):
        for ready in combinations_with_replacement(range(1, n + 1), n):
            if any(i >= last for i, last in enumerate(ready)):
                continue
            for h in range(4, n + 1):
                for d in range(2, h + 1):
                    chi = pieces(h, d)
                    if chi < 3 or h - 1 - (chi - 2) * d > 2:
                        continue
                    for word in (16, 32, 64):
                        base = Capacity(ready, h, word, word * n)
                        yield "profile", (h, d, word, ready), verify(base, d)
