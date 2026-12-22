"""A tiny relational oracle and executable propagation policies."""

from collections import deque
from dataclasses import dataclass


@dataclass(frozen=True)
class Trace:
    order: tuple
    reached: tuple
    first: tuple
    depth: tuple
    passes: tuple
    seeks: int


def seed_masks(graph, seeds, close):
    initial = [0] * len(graph)
    for i, s in enumerate(seeds):
        initial[s] = 1 << i
    if close:
        # Each start expands only through seed-to-seed edges.
        owners = set(seeds)
        for i, s in enumerate(seeds):
            visited = {s}
            todo = [s]
            while todo:
                target = todo.pop()
                initial[target] |= 1 << i
                for v in graph[target]:
                    if v in owners and v not in visited:
                        visited.add(v)
                        todo.append(v)
    return initial


def run(graph, seeds, barrier, close):
    """One pending entry per vertex. Closed schedules get the same aliases."""
    reached = seed_masks(graph, seeds, close)
    pending = reached.copy()
    records = [[] for _ in graph]
    first = [0] * len(graph)
    queue = deque((s, 0) for s in seeds)
    order = []
    while queue:
        entries = []
        for _ in range(len(queue) if barrier else 1):
            u, depth = queue.popleft()
            if not records[u]:
                order.append(u)
                first[u] = pending[u]
            if records[u] and records[u][-1] >= depth:
                raise AssertionError("non-increasing activation depth")
            records[u].append(depth)
            entries.append((u, depth, pending[u]))
            pending[u] = 0
        for u, depth, delta in entries:
            for v in graph[u]:
                fresh = delta & ~reached[v]
                if fresh:
                    if not pending[v]:
                        queue.append((v, depth + 1))
                    pending[v] |= fresh
                    reached[v] |= fresh
    passes = tuple(map(len, records))
    work = sum(p * (len(graph[v]) + 1) for v, p in enumerate(passes))
    return Trace(tuple(order), tuple(reached), tuple(first), tuple(map(tuple, records)), passes, work)


def distances(graph, sources):
    d = [None] * len(graph)
    for x in sources:
        d[x] = 0
    q = deque(sources)
    while q:
        u = q.popleft()
        for v in graph[u]:
            if d[v] is None:
                d[v] = d[u] + 1
                q.append(v)
    return d


def profile(graph, seeds, close):
    masks = seed_masks(graph, seeds, close)
    columns = [distances(graph, [u for u in seeds if masks[u] & (1 << i)]) for i in range(len(seeds))]
    return tuple(tuple(sorted({x for x in row if x is not None})) for row in zip(*columns, strict=True))


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def evaluate(graph, seeds):
    traces = [run(graph, seeds, barrier=i % 2, close=i >= 2) for i in range(4)]
    f, b, a, c = traces
    plain = profile(graph, seeds, False)
    closed = profile(graph, seeds, True)
    independent = [0] * len(graph)
    for i, s in enumerate(seeds):
        for v, d in enumerate(distances(graph, [s])):
            if d is not None:
                independent[v] |= 1 << i
    q = len(seeds)
    require(f.reached == b.reached == a.reached == c.reached == tuple(independent), "different supports")
    require(f.order == b.order == a.order == c.order, "different insertion order")
    require(b.depth == plain and c.depth == closed, "wrong shortest levels")
    for v in f.order:
        require(set(closed[v]) <= set(plain[v]), "new level")
        for online, levels in ((f, plain), (a, closed)):
            require(
                online.depth[v][0] == levels[v][0] and online.depth[v][-1] <= levels[v][-1], "depth span"
            )
            require(2 * online.passes[v] <= max(2, q) * len(levels[v]), "FIFO separation")
        require(f.first[v] & ~a.first[v] == 0, "first-pop regression")
        require(2 * a.passes[v] <= max(2, q - 1) * f.passes[v], "asynchronous closure")
        if f.passes[v] == 2 and a.first[v].bit_count() == 1:
            require(a.passes[v] == 2, "colored trace")
        if a.passes[v] == 1 and f.passes[v] == q:
            require(c.passes[v] == 1, "single owner")
    return traces
