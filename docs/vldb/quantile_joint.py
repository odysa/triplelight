"""Certify the tradeoff between the number and size of outside clock changes."""

from argparse import ArgumentParser
from heapq import heappop, heappush
from pathlib import Path
from typing import NamedTuple

from . import dispatch, quantile_bounds
from .role_costs import require


COHORT = "924ec65c52f708b808c0c4339cab93611aea4a368496237b666fad8d678f1680"


class Point(NamedTuple):
    changes: int
    displacement_ns: int


def intervals(observed):
    """Ordered groups, omitting empty gaps and repeated ranks but preserving ties."""
    start = low = 0
    for stop in sorted({quantile_bounds.rank(len(observed), p) for p in (50, 95, 99)}):
        key = observed[stop-1]
        if stop > start+1:
            yield stop-start-1, low, key
        yield 1, key, key
        start, low = stop, key
    if start < len(observed):
        yield len(observed)-start, low, None


def _arcs(heaps, owner):
    """Cheapest reassignment per ordered pair of groups in the residual network."""
    for source, row in enumerate(heaps):
        for dest, heap in enumerate(row):
            while heap and owner[heap[0][1]] != source:
                heappop(heap)
            if heap:
                cost, clock = heap[0]
                yield source, dest, cost, clock


def _augment(cost, arcs, used, capacity):
    """Find a shortest path from the incoming clock to any unfilled group."""
    dist = list(cost)
    previous = [None] * len(capacity)
    for _ in range(len(capacity)-1):
        changed = False
        for source, dest, delta, clock in arcs:
            if dist[source] + delta < dist[dest]:
                dist[dest] = dist[source] + delta
                previous[dest] = source, clock
                changed = True
        if not changed:
            break
    candidates = (j for j, n in enumerate(capacity) if used[j] < n)
    return min(candidates, key=dist.__getitem__), previous


def _assign(costs, capacity):
    """Insert every outside clock once, leaving room for the free clocks."""
    owner = [None] * len(costs)
    used = [0] * len(capacity)
    heaps = [[[] for _ in capacity] for _ in capacity]
    for i, cost in enumerate(costs):
        dest, previous = _augment(cost, list(_arcs(heaps, owner)), used, capacity)
        used[dest] += 1
        for _ in capacity:
            old = previous[dest]
            clock = i if old is None else old[1]
            owner[clock] = dest
            row = costs[clock]
            for target, heap in enumerate(heaps[dest]):
                if target != dest:
                    heappush(heap, (row[target] - row[dest], clock))
            if old is None:
                break
            dest = old[0]
        else:
            raise ValueError("cycle on an augmenting path")
    return owner


def certify(costs, capacity, owner):
    """Check a feasible assignment and a matching lower bound, without trusting any path."""
    used, price = [0] * len(capacity), [0] * len(capacity)
    for chosen in owner:
        require(type(chosen) is int and 0 <= chosen < len(capacity), "invalid slot")
        used[chosen] += 1
    require(all(n <= bound for n, bound in zip(used, capacity)), "too many assignments")
    # Difference constraints at every assigned clock. Any feasible dual
    # attaining equality has a least nonnegative solution with simple paths.
    for _ in range(len(capacity)-1):
        for row, chosen in zip(costs, owner, strict=True):
            paid = row[chosen] + price[chosen]
            for j, cost in enumerate(row):
                price[j] = max(price[j], paid-cost)
    actual = sum(row[j] for row, j in zip(costs, owner, strict=True))
    floor = sum(min(c+p for c, p in zip(row, price, strict=True)) for row in costs)
    floor -= sum(n*p for n, p in zip(capacity, price))
    require(actual == floor, ("unproved assignment", actual, floor))


def _prices(reference, observed):
    """Group the slots once for any subsequent assignment objective."""
    target = sorted(observed)
    outside = list(reference)
    require(target and len(outside) <= len(target), "invalid population")
    require(all(type(t) is int and t >= 0 for t in outside + target), "invalid clock")
    groups = list(intervals(target))
    capacity = [n for n, _, _ in groups]
    distance = [[max(lo-t, 0, t-hi if hi is not None else 0) for _, lo, hi in groups]
                for t in outside]

    def minimize(penalty, unit):
        costs = [[penalty*(d > 0) + unit*d for d in row] for row in distance]
        owner = _assign(costs, capacity)
        certify(costs, capacity, owner)
        displacements = [row[j] for row, j in zip(distance, owner, strict=True)]
        return Point(sum(d > 0 for d in displacements), sum(displacements))

    n = len(outside)
    return minimize, minimize(1+n*max(outside + target), 1), minimize(1, n+1)


def extremes(reference, observed):
    """Return the two lexicographic optima, breaking ties on the other cost."""
    _, left, right = _prices(reference, observed)
    return left, right


def frontier(reference, observed):
    """Require a certified optimal point at *every* intermediate integer change count."""
    solve, left, right = _prices(reference, observed)
    found = {left, right}
    todo = [(left, right)]
    while todo:
        a, b = todo.pop()
        width = b.changes-a.changes
        if width > 1:
            c = solve(a.displacement_ns-b.displacement_ns, width)
            require(a.changes < c.changes < b.changes, ("unresolved interior", a, b))
            found.add(c)
            todo.extend(((a, c), (c, b)))
    return sorted(found)


def table(root=dispatch.ARCHIVE, *, raw=False, extended=False, full=False):
    """Require the same 1,211 typed bags before using their exact query times."""
    report = dispatch.report(root, raw=raw)
    if extended:
        # This validates the release count, all twelve controls and their matched cohorts.
        list(dispatch.table(report, extended=True))
    active = set(report["eligibility"]["eligible"])
    require(len(active) == 10, "changed observer")
    records = {}
    for tag, info, attempts in dispatch.campaigns(root, raw):
        require(report["coverage"][tag]["run"]["archive_sha256"] == info["archive_sha256"],
                "changed worker archive")
        records[tag] = attempts
    policies = dispatch.ORDER[1:] if extended else ("meeting",)
    for mode in ("ids", "http"):
        for policy in policies:
            a, b = f"full-crjmain-{mode}-base", f"full-crj1-{mode}-{policy}"
            for k in (a, b):
                score = report["coverage"][k]["scores"]
                matched = score["matched"]
                require(matched == score["typed"] and matched["cases_sha256"] == COHORT
                        and (matched["queries"], matched["rows"]) == (1211, 8880047),
                        "changed typed cohort")
            for name, attr, size in (("Typed", "clock_ns", 1211), ("All", "wall_ns", 2658)):
                def census(key):
                    return {r.case: getattr(r, attr) for r in records[key] if getattr(r, attr) is not None}
                base, treatment = census(a), census(b)
                require(len(base) == size and base.keys() == treatment.keys(), "changed clocks")
                fixed = [t for key, t in base.items() if key not in active]
                require(len(fixed) == (1202 if name == "Typed" else 2648), "changed outside set")
                points = frontier(fixed, treatment.values())
                first, second = points[0], points[-1]
                lower = quantile_bounds.bounds(fixed, treatment.values(), len(active))
                require(lower[:2] == (first.changes, second.displacement_ns), "different minima")
                for result in points if full else [first + second]:
                    cells = ["IDs" if mode == "ids" else "HTTP", name, policy,
                             *(f"{v:,}" for v in result)]
                    yield "| " + " | ".join(cells) + " |"


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    source = p.add_mutually_exclusive_group()
    source.add_argument("--published", type=Path, default=dispatch.ARCHIVE)
    source.add_argument("--large", type=Path)
    p.add_argument("--extended", action="store_true")
    p.add_argument("--frontier", action="store_true", help="print every certified pair")
    options = p.parse_args()
    print("\n".join(table(options.large or options.published, raw=options.large is not None,
                          extended=options.extended, full=options.frontier)))
