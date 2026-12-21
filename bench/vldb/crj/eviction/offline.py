"""Two independent eviction oracles for ordered online demands.

Only service vectors are constrained by certificates. A transition may
discard arbitrary suffixes and pays for every increment (including replay).
"""
from math import prod

from ..oracle.graph import LimitExceeded


def _capacity(value):
    if type(value) is not int or value < 0:
        raise ValueError("expected a nonnegative event capacity")


def _lattice(bounds, capacity, limit):
    """Layers by total number of records. Keep partial, non-threshold levels."""
    zero = (0,) * len(bounds)
    ids = {zero: 0}
    states = [zero]
    arcs = []
    for i, lower in enumerate(states):
        if sum(lower) >= capacity:
            continue
        for j, bound in enumerate(bounds):
            if lower[j] < bound:
                upper = lower[:j] + (lower[j] + 1,) + lower[j + 1:]
                if upper not in ids:
                    if len(states) >= limit:
                        raise LimitExceeded("eviction_vectors")
                    ids[upper] = len(states)
                    states.append(upper)
                arcs.append((i, ids[upper]))
    return states, arcs


def dynamic(rows, certificates, capacity, *, limit=100_000):
    """Exact cost via free downward and unit upward sweeps. None means impossible."""
    _capacity(capacity)
    bounds = {}
    for s, t in rows:
        points = certificates[s, t].points
        bounds[0, s] = max(bounds.get((0, s), 0), points[-1][0])
        bounds[1, t] = max(bounds.get((1, t), 0), points[0][1])
    index = {root: i for i, root in enumerate(bounds)}
    states, arcs = _lattice(tuple(bounds.values()), capacity, limit)
    unreachable = capacity * len(rows) + 1
    costs = [unreachable] * len(states)
    costs[0] = 0
    for s, t in rows:
        for lo, hi in reversed(arcs):
            if costs[hi] < costs[lo]:
                costs[lo] = costs[hi]
        for lo, hi in arcs:
            if costs[lo] + 1 < costs[hi]:
                costs[hi] = costs[lo] + 1
        i, j = index[0, s], index[1, t]
        cert = certificates[s, t]
        for at, state in enumerate(states):
            if not cert.decided(state[i], state[j]):
                costs[at] = unreachable
    answer = min(costs)
    return None if answer == unreachable else answer


def _belady(bundles, capacity):
    """Keep the soonest needed optional records, counting whole ranges at once."""
    resident = {}
    cost = 0
    for i, mandatory in enumerate(bundles):
        for role, count in mandatory.items():
            have = resident.get(role, 0)
            if have < count:
                cost += count - have
                resident[role] = count
        if sum(resident.values()) <= capacity:
            continue
        keep = mandatory.copy()
        room = capacity - sum(keep.values())
        for future in bundles[i + 1:]:
            if not room:
                break
            for role, size in future.items():
                already = keep.get(role, 0)
                useful = min(resident.get(role, 0), size)
                if useful > already:
                    take = min(room, useful - already)
                    keep[role] = already + take
                    room -= take
        resident = keep
    return cost


def calendar(rows, certificates, capacity, *, limit=100_000):
    """Enumerate minimal witness choices, never individual tokens or service states."""
    _capacity(capacity)
    options = [
        [{(0, s): a, (1, t): b} for a, b in certificates[s, t].points if a + b <= capacity]
        for s, t in rows
    ]
    if any(not points for points in options):
        return None
    if prod(map(len, options)) > limit:
        raise LimitExceeded("eviction_calendars")
    # Every distinct demanded token must be bought at least once.
    # Prune on that lower bound. Only branch on actual choices, so
    # recursion depth is at most the log2 of the calendar limit.
    bundles = [row[0] for row in options]
    active = [i for i, row in enumerate(options) if len(row) > 1]
    best = _belady(bundles, capacity)

    def branch(level, lengths, distinct):
        nonlocal best
        if distinct >= best:
            return
        if level == len(active):
            best = min(best, _belady(bundles, capacity))
            return
        i = active[level]
        for choice in options[i]:
            extended = lengths.copy()
            cost = distinct
            for root, required in choice.items():
                old = extended.get(root, 0)
                if required > old:
                    cost += required - old
                    extended[root] = required
            bundles[i] = choice
            branch(level + 1, extended, cost)

    forced = {}
    for row in options:
        if len(row) == 1:
            for root, count in row[0].items():
                forced[root] = max(count, forced.get(root, 0))
    if active:
        branch(0, forced, sum(forced.values()))
    return best
