"""Partition terminal events by minimum flow on contiguous topological intervals."""
from collections import Counter
from dataclasses import dataclass


@dataclass(frozen=True)
class Cover:
    chains: tuple
    antichain: tuple


def _join(incoming, flags, paths, lo, hi, stats):
    """Shrink the union of the child covers using only the induced request graph."""
    start = 2*(hi-lo)
    stop = start+1
    links = [[] for _ in range(stop+1)]
    units, lower = [], []
    source, sink, visits, hops = Counter(), Counter(), Counter(), Counter()
    for path in paths:
        source[path[0]] += 1
        sink[path[-1]] += 1
        visits.update(path)
        hops.update(zip(path, path[1:]))

    def add(u, v, floor, flow):
        edge = len(units)
        units.append(flow)
        lower.append(floor)
        links[u].append((v, edge, 1))
        links[v].append((u, edge, -1))

    for e in range(lo, hi):
        a = 2*(e-lo)
        add(start, a, 0, source[e])
        add(a, a+1, int(flags[e]), visits[e])
        add(a+1, stop, 0, sink[e])
        for prev in incoming[e]:
            if lo <= prev:
                add(2*(prev-lo)+1, a, 0, hops[prev, e])

    stats["merge_vertices"] += hi-lo
    stats["merge_arcs"] += len(units)
    value = len(paths)
    while True:
        pred = [None]*len(links)
        pred[start] = ()
        todo = [start]
        seen = 0
        while todo and pred[stop] is None:
            here = todo.pop()
            for after, edge, sign in links[here]:
                seen += 1
                if pred[after] is not None:
                    continue
                if sign > 0 and units[edge] == lower[edge]:
                    continue
                pred[after] = here, edge, sign
                todo.append(after)
        stats["searches"] += 1
        stats["residual_scans"] += seen
        if pred[stop] is None:
            break
        value -= 1
        here = stop
        while here != start:
            here, edge, sign = pred[here]
            units[edge] -= sign
    cut = tuple(u for u in range(lo, hi) if flags[u] and
                pred[2*(u-lo)] is not None and pred[2*(u-lo)+1] is None)
    if len(cut) != value:
        raise ArithmeticError("cut and flow disagree")
    result = []
    for _ in range(value):
        path = []
        here = start
        while here != stop:
            for after, edge, sign in links[here]:
                if sign > 0 and units[edge]:
                    units[edge] -= 1
                    if after < start and after % 2 == 0:
                        path.append(lo+after//2)
                    here = after
                    break
            else:
                raise ArithmeticError("broken flow")
        result.append(path)
    return result, cut


def cover(incoming, terminals, *, cap=None, stats=None):
    """Return a minimum partition and a matching obstruction.

    With a cap, reject at the first interval requiring more chains.
    A rejected input returns only the incomparable terminal certificate.
    """
    n = len(incoming)
    flags = [False]*n
    for t in terminals:
        if not 0 <= t < n:
            raise ValueError("unknown terminal")
        flags[t] = True
    events = [i for i, active in enumerate(flags) if active]
    if not events or cap is not None and cap < 1:
        raise ValueError("need a terminal and a positive optional cap")
    for i, prev in enumerate(incoming):
        if len(set(prev)) != len(prev) or any(not 0 <= j < i for j in prev):
            raise ValueError("expected distinct topological predecessors")
    if stats is None:
        stats = Counter()

    def divide(a, b):
        if b-a == 1:
            return [[events[a]]], (events[a],)
        mid = (a+b)//2
        left, low = divide(a, mid)
        if not left:
            return [], low
        right, high = divide(mid, b)
        if not right:
            return [], high
        paths, witness = _join(incoming, flags, left+right,
                               events[a], events[b-1]+1, stats)
        if cap is not None and len(witness) > cap:
            return [], witness[:cap+1]
        return paths, witness

    paths, witness = divide(0, len(events))
    chains = []
    for path in paths:
        chain = []
        for t in path:
            if flags[t]:
                flags[t] = False
                chain.append(t)
        if not chain:
            raise ArithmeticError("redundant covering path")
        chains.append(tuple(chain))
    return Cover(tuple(chains), witness)
