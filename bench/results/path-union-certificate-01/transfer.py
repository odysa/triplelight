"""Independent recursive model of the rank-prefix and exhaustion shortcuts.

Called by verify.py. Rebuild bucket membership and track exhausted arms with
sets. No implementation of packed fields or native storage is needed.
"""

from collections import namedtuple
from math import inf

from oracle import certificate, dense, policy, traverse

Trial = namedtuple("Trial", "events survivors steps probes")


def walk(ids, graph, mode):
    active, boundaries, seen_loop = [], [], set()
    fresh, keep = set(range(len(ids))), set(ids)
    events, seeks, steps = [], [], []
    prefix = 0

    def visit(x, root):
        nonlocal prefix
        slot = len(active)
        active.append(x)
        boundaries.append(slot)
        if mode == "J" and prefix == slot and x == root + slot:
            prefix += 1
        fresh.remove(x)
        start = root
        empty = set()
        while True:
            c = boundaries[-1]
            singleton = slot == c == len(active) - 1 and x not in seen_loop
            covered = root + min(prefix, c)
            assert active[:prefix] == list(range(root, root + prefix))
            older = {active[i]: i for i in range(prefix, c)}
            buckets = {}
            for y in older:
                buckets.setdefault(y // 64, []).append(y)
            if start < covered:
                r = start
            else:
                end = min((y for y in fresh if y >= start), default=len(ids))
                if singleton and start <= x:
                    end = min(end, x)
                r = end
                for bucket in sorted(buckets):
                    candidates = [y for y in buckets[bucket] if start <= y < end]
                    if candidates:
                        r = min(candidates)
                        break
            if r == len(ids):
                break
            target = inf
            before = len(seeks)
            for a, arm in enumerate(graph[ids[x]]):
                if a in empty:
                    continue
                z = next((u for u in arm if u >= ids[r]), inf)
                seeks.append((ids[x], a, ids[r], z))
                if z == inf and mode == "M3":
                    empty.add(a)
                target = min(target, z)
                if z == ids[r]:
                    break
            steps.append((ids[x], ids[r], target, len(seeks) - before))
            if target == inf:
                break
            start = r
            while start < len(ids) and ids[start] < target:
                start += 1
            if start == len(ids) or ids[start] != target:
                continue
            y, start = start, start + 1
            if y in fresh:
                events.append(("tree", ids[x], ids[y]))
                visit(y, root)
            elif y == x:
                seen_loop.add(x)
                if singleton:
                    events.append(("loop", ids[x], ids[x]))
            elif y < covered or y in older:
                pos = y - root if y < covered else older[y]
                events.append(("merge", ids[x], ids[y]))
                while boundaries[-1] > pos:
                    boundaries.pop()
        if boundaries[-1] == slot:
            boundaries.pop()
            if len(active) == slot + 1 and x not in seen_loop:
                keep.remove(ids[x])
            del active[slot:]
            prefix = min(prefix, slot)

    while fresh:
        visit(min(fresh), min(fresh))
    return Trial(tuple(events), tuple(sorted(keep)), steps, seeks)


def compare(ids, graph):
    e = walk(ids, graph, "E")
    j = walk(ids, graph, "J")
    m = walk(ids, graph, "M3")
    ref = traverse(ids, graph)
    events, required = dense(ids, graph)
    assert e == j
    assert tuple(e.steps) == ref.calls
    assert e.events == m.events == events
    assert e.survivors == m.survivors == ref.survivors
    assert [t[:3] for t in e.steps] == [t[:3] for t in m.steps]
    # Independently derive the remaining probes from the unmodified stream.
    predicted, exhausted = [], set()
    for x, a, r, z in e.probes:
        if (x, a) in exhausted:
            assert z == inf
            continue
        predicted.append((x, a, r, z))
        if z == inf:
            exhausted.add((x, a))
    assert m.probes == predicted
    q = sum(len(block) for x in ids for block in certificate(graph[x], required[x]))
    assert len(e.steps) <= q <= len(m.probes) <= len(e.probes)
    return len(e.steps), q, len(e.probes), len(m.probes)


def check_variants():
    ids = (1, 3, (1 << 64) - 1)
    for mask in range(512):
        graph = {}
        for i, x in enumerate(ids):
            arms = [[2], [4]]
            for j, y in enumerate(ids):
                if (mask >> (3 * i + j)) & 1:
                    arms[(i + j) % 2].append(y)
                    if (i + 2 * j) % 3 == 0:
                        arms[1 - (i + j) % 2].append(y)
            graph[x] = tuple(tuple(sorted(row)) for row in arms)
        compare(ids, graph)

    # Starting at a later root, then crossing a rank bucket boundary.
    edges = ((), (), (4, 5, 7), (3, 6), (4,), (), (5,))
    compare(tuple(range(1, 8)), {i: (row,) for i, row in enumerate(edges, 1)})
    compare(tuple(range(1, 129)), {x: ((65,) if x in (1, 128) else
                                      (x + 1,) if x >= 65 else (),) for x in range(1, 129)})
    assert compare((1, 2), {1: ((), (1, 2)), 2: ((1,), ())}) == (3, 3, 5, 4)
    assert compare((1, 3), {1: ((2, 3), (3,)), 3: ((1,), ())}) == (3, 3, 4, 4)
    assert compare((1, 2), {1: ((1,), (2,)), 2: ((1,), ())}) == (3, 3, 4, 4)

    # Six projected subjects, an outside source, and only outside successors.
    ids = tuple(range(1, 12, 2))
    row = (tuple(range(2, 13, 2)), (14,))
    for arms in (row, row[::-1]):
        graph = {x: arms for x in ids}
        graph[13] = (ids, ())
        targets = set().union(*(arm for r in graph.values() for arm in r))
        assert set(graph) & targets == set(ids)
        assert compare(ids, graph) == (21, 27, 42, 42)
        _, _, calls, probes = walk(ids, graph, "M3")
        demands = dense(ids, graph)[1]
        assert sum(cost for x in ids for _, _, cost in
                   policy(arms, demands[x], (0, 1))) == 27
        # The even targets give a distinct gap at each suffix coordinate.
        # The list containing only 14 gives one gap. The counts are independent of order.
        assert all(z < inf for _, _, _, z in probes)
        for i, x in enumerate(ids):
            assert [r for u, r, _, _ in calls if x == u] == list(ids[i:])
            assert len({(a, z) for u, a, _, z in probes if x == u}) == len(ids) - i + 1
    print("rank prefix and exhaustion checks on 512 graphs and directed examples passed")
    print("outside targets in either arm order, union steps 21, optimum 27, probes 42")
