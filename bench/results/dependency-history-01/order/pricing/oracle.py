"""Independent FIFO executions, with a separate first-arrival replay oracle."""
from clipped import price_only, quote


def reader(graph, root):
    # The test harness stores every state, never the query operator.
    queue = [root]
    seen = {root}
    mask = 0
    states = [(0, False)]
    for x in queue:
        for y in sorted(graph.get(x, ())):
            mask |= 1 << y
            states.append((mask, False))
            if y not in seen:
                seen.add(y)
                queue.append(y)
        states.append((mask, False))
    states[-1] = mask, True
    return states


def tapes(edges, menu):
    graph = {}, {}
    for s, t in edges:
        graph[0].setdefault(s, set()).add(t)
        graph[1].setdefault(t, set()).add(s)
    return {key: reader(graph[key[0]], key[1])
            for key in {v for s, t in menu for v in ((0, s), (1, t))}}


def arrivals(tape):
    events = {}
    current = 0
    for depth, (seen, done) in enumerate(tape):
        delta = seen ^ current
        assert not delta & (delta - 1) and not current & delta
        if delta:
            events[delta.bit_length() - 1] = depth
        current = seen
        assert done == (depth + 1 == len(tape))
    return events


def corners(known, menu, mixed):
    hit = {key: arrivals(z) for key, z in known.items()}
    result = {}
    for s, t in set(menu):
        f, r = hit[0, s], hit[1, t]
        assert (t in f) == (s in r)
        if t not in f:
            assert not f.keys() & r.keys()
        a, b = f.get(t, len(known[0, s]) - 1), r.get(s, len(known[1, t]) - 1)
        proofs = [(a, 0), (0, b)]
        if mixed:
            proofs.extend((f[x], r[x]) for x in f.keys() & r.keys())
        result[s, t] = proofs
    return result


def actual(menu, proof):
    depth = {v: 0 for s, t in menu for v in ((0, s), (1, t))}
    rounds = 0
    for s, t in menu:
        x, y = depth[0, s], depth[1, t]
        gap = min(max(0, a - x, b - y) for a, b in proof[s, t])
        depth[0, s], depth[1, t] = x + gap, y + gap
        rounds += gap
    assert sum(depth.values()) == 2 * rounds
    return rounds, depth


def restrict(full, caps):
    assert all(0 <= caps[k] < len(v) for k, v in full.items())
    return {k: v[:caps[k] + 1] for k, v in full.items()}


def verify(q, full, proof, caps, mixed):
    retained = restrict(full, caps)
    price = quote(q, retained, mixed)
    target, end = actual(q, proof)
    unseen = sum(max(0, end[k] - caps[k]) for k in caps)
    assert 0 <= unseen <= price.solo
    assert bool(unseen) == bool(price.solo)
    assert price.paired + unseen <= target <= price.high
    assert price.high <= sum(caps.values())
    assert sum(caps.values()) != 0 or not q
    if q:
        assert 2 * target <= 2 * sum(caps.values())
    frontier = dict(caps)

    def fetch(key, index):
        assert index == frontier[key] + 1 and index <= end[key]
        frontier[key] = index
        return full[key][index]

    cost, extra = price_only(q, retained, mixed, price, fetch)
    assert cost == target and extra == min(unseen, max(price.solo - 1, 0))
    assert sum(frontier.values()) == sum(caps.values()) + extra
    return price, target, unseen, extra
