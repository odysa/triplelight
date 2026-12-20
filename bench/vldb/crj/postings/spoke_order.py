"""Ordering with full-profile advice, isolated from the blind prefix schedules."""
from dataclasses import dataclass
from itertools import groupby

from ..oracle.graph import offline


@dataclass(frozen=True)
class Advice:
    cost: int
    order: tuple
    reverse: int
    forward: dict
    profile_events: int
    changes: int
    cycles: int


def _cycles(parent):
    """Disjoint directed cycles of a partial function."""
    done = set()
    for start in parent:
        path = {}
        v = start
        while v in parent and v not in done and v not in path:
            path[v] = len(path)
            v = parent[v]
        if v in path:
            yield tuple(path)[path[v]:]
        done.update(path)


def _dependency_order(sources, parent):
    done = set()
    for s in sources:
        path = []
        while s not in done:
            path.append(s)
            done.add(s)
            if s not in parent:
                break
            s = parent[s]
        yield from reversed(path)


def _dependencies(rows, target, adj, truth):
    """Return the sole possible prior row and its required forward rank."""
    link, price = {}, {}
    for s, _ in rows:
        positive = truth[s, target]
        neighbors = adj.get(s, ())
        first = next(((k, v) for k, v in enumerate(neighbors, 1) if v != s), None)
        if first is None:
            continue
        rank, v = first
        if v == target or truth.get((v, target)) is not positive:
            continue
        if positive or sum(w != s for w in neighbors) == 1:
            link[s] = v
            price[s] = rank if positive else len(neighbors)+1
    return link, price


def width_one(graph, sources, target, plus=True, inverse=False, *, max_events=500_000):
    """Find an optimal order and directional plan for one shared target."""
    sources = tuple(dict.fromkeys(sources))
    rows = [(s, target) for s in sources]
    full = offline(graph, rows, plus, inverse, max_events=max_events)
    adj, _ = graph.orient(inverse)
    active = [p for p in rows if graph.free(*p, plus) is None]
    parent, price = _dependencies(active, target, adj, full.decisions)
    cycles = list(_cycles(parent))
    owner = {s: i for i, cycle in enumerate(cycles) for s in cycle}
    curves = {s: full.meeting[s, target].points for s in sources}
    direct = {s: points[-1][0] for s, points in curves.items()}
    changes = sorted((y, s, x) for s, points in curves.items() for x, y in points[:-1])

    def base(s):
        return min(direct[s], price.get(s, direct[s]))

    extra = [min(direct[s]-base(s) for s in cycle) for cycle in cycles]
    total = sum(map(base, sources)) + sum(extra)
    best, reverse = total, 0
    for y, batch in groupby(changes, key=lambda event: event[0]):
        for _, s, rank in batch:
            old = base(s)
            direct[s] = rank
            total += base(s)-old
            if s in owner:
                i = owner[s]
                # Direct costs only decrease. A cycle's cheapest break
                # can therefore only stay put or switch to this vertex.
                penalty = rank-base(s)
                if penalty < extra[i]:
                    total += penalty-extra[i]
                    extra[i] = penalty
        if total+y < best:
            best, reverse = total+y, y

    direct = {s: next(x for x, y in points if y <= reverse) for s, points in curves.items()}
    need = {s: v for s, v in parent.items() if price[s] < direct[s]}
    for cycle in cycles:
        anchor = min(cycle, key=lambda s: (direct[s]-base(s), s))
        need.pop(anchor, None)
    order = tuple(_dependency_order(sources, need))
    position = {s: i for i, s in enumerate(order)}
    paid = {s: price[s] if s in need else direct[s] for s in sources}
    if (sum(paid.values())+reverse != best
            or any(position[h] >= position[s] for s, h in need.items())):
        raise ArithmeticError("invalid chronological allocation")
    return Advice(best, order, reverse, paid, full.work, len(changes), len(cycles))
