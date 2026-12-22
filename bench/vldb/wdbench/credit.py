"""Recover exact costs and a feasible placement of extra reads under cumulative call limits."""
from typing import NamedTuple

from aligned_groups import select
from audit_pack import require, uint


# Cost at each possible number of extra calls. A four-descriptor opening
# uses two disjoint two-descriptor submissions, never four at once.
VECTORS = {0: 0, 2: 1, 3: 1, 4: 2}
BYTES = {0: 0, 2: 32, 3: 48, 4: 32}
KINDS = {(0,): 1, (4, 0): 0, (2, 0): 1, (4, 2, 0): 1, (3, 2, 0): 2}


def curve(q):
    result = tuple(select(q, n) for n in range(q.total, q.scalar + 1))
    require(all(p.calls == q.total + d for d, p in enumerate(result)), "redundant option")
    values = tuple(p.descriptors for p in result)
    require(values in KINDS, "unrecognized alignment")
    return values


class Opening(NamedTuple):
    at: int
    held: int
    menu: tuple


class Problem(NamedTuple):
    peak: int
    credit: tuple
    reserve: int
    openings: tuple

    def validate(self):
        require(uint(self.peak) and self.credit and all(map(uint, self.credit))
                and uint(self.reserve) and self.reserve <= self.credit[-1], "invalid limits")
        previous = -1
        for p in self.openings:
            require(uint(p.at) and previous < p.at < len(self.credit)
                    and uint(p.held) and p.held <= self.peak
                    and all(map(uint, p.menu)) and p.menu in KINDS, "invalid opening")
            previous = p.at

    def limits(self):
        # Collapse intervening requests *only* for offline optimization.
        # At a non-opening the extra spend so far cannot change.
        for i, p in enumerate(self.openings):
            if i + 1 < len(self.openings):
                yield p, min(self.credit[p.at:self.openings[i + 1].at])
            else:
                yield p, min(min(self.credit[p.at:]), self.credit[-1] - self.reserve)


class Measure(NamedTuple):
    descriptors: int
    vectors: int
    peak: int
    scratch: int


def cost(instance, extras):
    descriptors = vectors = scratch = 0
    peak = instance.peak
    for p, delta in zip(instance.openings, extras, strict=True):
        require(uint(delta) and delta < len(p.menu), "invalid spending")
        d = p.menu[delta]
        descriptors += d
        vectors += VECTORS[d]
        peak = max(peak, p.held + BYTES[d])
        scratch = max(scratch, BYTES[d])
    return Measure(descriptors, vectors, peak, scratch)


def deficits(instance, extras):
    """Return every offending zero-based request, including the final required saving."""
    i = spend = 0
    bad = []
    last = len(instance.credit) - 1
    for at, credit in enumerate(instance.credit):
        if i < len(instance.openings) and instance.openings[i].at == at:
            spend += extras[i]
            i += 1
        shortage = spend - credit + (instance.reserve if at == last else 0)
        if shortage > 0:
            bad.append((at, shortage))
    return bad


def latest(instance):
    """Three nested ranks. Spend as late as possible inside each class."""
    z = r = x = 0
    for p, limit in instance.limits():
        n = len(p.menu) - 1
        tier = KINDS[p.menu]
        z = min(limit, z + (n if tier == 0 else 0))
        r = min(limit, r + (n if tier <= 1 else 0))
        x = min(limit, x + n)
    counts = [z, r - z, x - r]
    extras = []
    for p in reversed(instance.openings):
        tier = KINDS[p.menu]
        delta = min(counts[tier], len(p.menu) - 1)
        counts[tier] -= delta
        extras.append(delta)
    extras.reverse()
    require(counts == [0, 0, 0] and not deficits(instance, extras), "invalid rank witness")
    initial = cost(instance, [0] * len(extras))
    achieved = cost(instance, extras)
    require(initial.descriptors - achieved.descriptors == 2*r + 2*z + 3*(x-r)//2
            and initial.vectors - achieved.vectors == r + z + (x-r)//2, "unattained rank bound")
    return (z, r, x), extras


def greedy(instance, reserve):
    """Reads only the original credit through the current opening, with a predeclared target."""
    spent = 0
    extras = []
    for p in instance.openings:
        available = max(0, instance.credit[p.at] - reserve - spent)
        delta = min(available, len(p.menu) - 1)
        spent += delta
        extras.append(delta)
    return extras


def fit(instance, limit, combined):
    """Cheapest calls independently at this workspace, then test the complete timeline."""
    require(limit >= (instance.peak if combined else 0), "smaller than original reservation")
    return [next(i for i, d in enumerate(p.menu) if BYTES[d] + (p.held if combined else 0) <= limit)
            for p in instance.openings]


def minimum(instance, combined):
    first = instance.peak if combined else 0
    lo, hi = first, first + 48
    while lo < hi:
        mid = (lo + hi) // 2
        if deficits(instance, fit(instance, mid, combined)):
            lo = mid + 1
        else:
            hi = mid
    failed = deficits(instance, fit(instance, lo - 1, combined)) if lo > first else []
    require(not deficits(instance, fit(instance, lo, combined))
            and (lo == first or failed), "missing workspace certificate")
    return lo, failed[0] if failed else None


def watermark(instance, combined):
    """Prefix optimum only, no prediction or route. Keep at most 48 active thresholds."""
    histogram = {}
    peak = spent = i = 0
    for at, credit in enumerate(instance.credit):
        if i < len(instance.openings) and instance.openings[i].at == at:
            p = instance.openings[i]
            held = p.held if combined else 0
            peak = max(peak, held)
            while histogram and min(histogram) <= peak:
                spent -= histogram.pop(min(histogram))
            for d in p.menu[:-1]:
                key = held + BYTES[d]
                if key > peak:
                    histogram[key] = histogram.get(key, 0) + 1
                    spent += 1
            i += 1
        if at == len(instance.credit) - 1:
            credit -= instance.reserve
        while spent > credit:
            key = min(histogram)
            spent -= histogram.pop(key)
            peak = max(peak, key)
        require(spent <= credit and len(histogram) <= 48, "workspace threshold accounting")
    return max(peak, instance.peak if combined else 0)


def constrained(instance, ceiling):
    """Shift every menu by its mandatory local spending before applying the same ranks."""
    floor = fit(instance, ceiling, True)
    require(not deficits(instance, floor), "insufficient workspace")
    demand = [0] * len(instance.credit)
    shifted = []
    for p, delta in zip(instance.openings, floor, strict=True):
        demand[p.at] = delta
        shifted.append(p._replace(menu=p.menu[delta:]))
    balances = []
    spent = 0
    for target, delta in zip(instance.credit, demand, strict=True):
        spent += delta
        balances.append(target - spent)
    residual = instance._replace(credit=tuple(balances), openings=tuple(shifted))
    _, extra = latest(residual)
    return [a + b for a, b in zip(floor, extra, strict=True)]


def dynamic(instance, ceiling=None):
    """Independent path DP. Minimize each additive or maximum cost separately at each spend."""
    state = {0: Measure(0, 0, instance.peak, 0)}
    positions = {p.at: p for p in instance.openings}
    for at, cap in enumerate(instance.credit):
        if at == len(instance.credit) - 1:
            cap -= instance.reserve
        if at not in positions:
            state = {k: v for k, v in state.items() if k <= cap}
            continue
        p = positions[at]
        updated = {}
        for k, (d, v, peak, scratch) in state.items():
            for extra, charge in enumerate(p.menu):
                if k + extra > cap:
                    break
                workspace = BYTES[charge]
                if ceiling is not None and p.held + workspace > ceiling:
                    continue
                candidate = Measure(d + charge, v + VECTORS[charge],
                                    max(peak, p.held + workspace), max(scratch, workspace))
                if (prior := updated.get(k + extra)) is not None:
                    candidate = Measure(*(min(x, y) for x, y in zip(prior, candidate, strict=True)))
                updated[k + extra] = candidate
        state = updated
    require(state, "infeasible dynamic program")
    return Measure(*(min(xs) for xs in zip(*state.values(), strict=True)))
