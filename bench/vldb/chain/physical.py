"""Replay resource charges independently of the Rust queue and packed cells."""

from collections import deque

from .model import require, seed_masks


def requests(graph, seeds, arm):
    """Event addresses for hash probe verification.

    Keep current and next sets explicitly. A vertex with pending bits
    in both layers gets its next-layer position when the current set
    releases it. The independent model's layer *counts* do not depend
    on this tie rule.
    """
    barrier = arm % 2
    known = seed_masks(graph, seeds, arm >= 2)
    ready = {s: known[s] for s in seeds}
    queue = deque(seeds)
    future = {}
    yield from seeds
    while queue:
        u = queue.popleft()
        delta = ready.pop(u)
        if u in future:
            future[u] = future.pop(u)
        for v in graph[u]:
            yield v
            fresh = delta & ~known[v]
            if fresh:
                known[v] |= fresh
                if barrier:
                    future[v] = future.get(v, 0) | fresh
                else:
                    if v not in ready:
                        queue.append(v)
                    ready[v] = ready.get(v, 0) | fresh
        if barrier and not queue:
            ready, future = future, {}
            queue.extend(ready)


def budget(q, n):
    """Simulate requested capacities for the entry, index and transfer vectors."""
    current = peak = admitted = 16 * q
    cells = 0
    blocks = 0
    while cells < n:
        capacity = max(4, cells * 2)
        new_index = 2 * capacity * 4
        blocks += (2 * capacity + 63) // 64
        peak = max(peak, current + new_index)
        current += new_index - 2 * cells * 4
        new_cells = 32 * capacity
        peak = max(peak, current + new_cells)
        current += new_cells - 32 * cells
        admitted += new_cells + new_index
        cells = capacity
    if n > q:
        peak = max(peak, 32 * cells + 16 * n)
        admitted += 16 * n
    return peak, admitted, blocks


def probes(addresses, order):
    count = 0
    seen = []
    slots = [None] * 8

    def find(v):
        nonlocal count
        mixed = ((v + 1) * 0x9E3779B97F4A7C15) % (1 << 64)
        i = mixed * len(slots) // (1 << 64)
        count += 1
        while slots[i] not in (None, v):
            count += 1
            i = (i + 1) % len(slots)
        return i

    for v in addresses:
        i = find(v)
        if slots[i] is None:
            if len(seen) * 2 == len(slots):
                slots = [None] * (2 * len(slots))
                for x in seen:
                    slots[find(x)] = x
                i = find(v)
            slots[i] = v
            seen.append(v)
    require(tuple(seen) == order, "wrong insertion order")
    return count


def paid(graph, seeds):
    """Direct seed edges imply all transitive aliases via a paid q by q pass."""
    q = len(seeds)
    sources = set(seeds)
    changed = {t for s in seeds for t in graph[s] if t in sources and t != s}
    charge = q
    if changed:
        others = {t for s in seeds for t in graph[s]} - sources
        expansions = sum(t in others for s in changed for t in graph[s])
        charge += q * q + q + len(others) + expansions
    return sum(len(graph[s]) for s in seeds), charge
