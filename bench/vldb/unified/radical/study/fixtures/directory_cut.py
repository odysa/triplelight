"""Verify a nested hypergraph cut for compact direction storage."""

from collections import defaultdict, deque
from itertools import product
from random import Random


def labels(n, k=0):
    """All set partitions of ordered slots, with first-occurrence names."""
    if n == 0:
        yield ()
        return
    for g in range(k+1):
        for tail in labels(n-1, max(k, g+1)):
            yield (g, *tail)


def solve(arcs):
    flow = 0
    graph = defaultdict(lambda: defaultdict(int))
    for u, v, cap in arcs:
        graph[u][v] += cap
        graph[v][u] += 0
    while True:
        parent = {"s": None}
        todo = deque(["s"])
        while todo and "t" not in parent:
            v = todo.popleft()
            for w, cap in graph[v].items():
                if cap > 0 and w not in parent:
                    todo.append(w)
                    parent[w] = v
        if "t" not in parent:
            return flow, parent.keys()
        path = []
        node = "t"
        while node != "s":
            path.append((parent[node], node))
            node = parent[node]
        change = min(graph[u][v] for u, v in path)
        for u, v in path:
            graph[u][v] -= change
            graph[v][u] += change
        flow += change


def compact(labels, prices, lines, touch, split):
    # Binary layers permit exhaustive checks on tiny partial blocks.
    arcs = []
    infinite = 1 + sum(a for a, _ in prices)
    for i, (a, b) in enumerate(prices):
        arcs.extend([("s", i, a), (i, "t", b)])
    for j, weight in enumerate(lines):
        arcs.append((("line", j), "t", weight))
    for g, dirty in enumerate(touch):
        for j in dirty:
            arcs.append((g, ("line", j), infinite))
    previous = list(zip(labels, labels))
    for level, tolls in enumerate(split):
        current = []
        for j, price in enumerate(tolls):
            a, b = (level, j, 0), (level, j, 1)
            current.append((a, b))
            arcs.append((a, b, price))
            for u, v in previous[2*j:2*j+2]:
                arcs.append((u, a, infinite))
                arcs.append((b, v, infinite))
        previous = current
    value, reached = solve(arcs)
    return value, set(range(len(prices))) & reached


def exhaustive(labels, prices, lines, touch, split):
    best = 1 + sum(a for a, _ in prices)
    least = set()
    for bits in product((0, 1), repeat=len(prices)):
        chosen = {i for i, b in enumerate(bits) if b}
        cost = sum(pair[b] for pair, b in zip(prices, bits, strict=True))
        dirty = set().union(*(touch[i] for i in chosen))
        cost += sum(lines[i] for i in dirty)
        span = 1
        for tolls in split:
            span *= 2
            for j, price in enumerate(tolls):
                if len({bits[g] for g in labels[j*span:j*span+span]}) > 1:
                    cost += price
        if cost < best:
            best, least = cost, chosen
        elif cost == best:
            least &= chosen
    return best, least


def check():
    # A group with a strictly unfavorable unary term can still be necessary.
    assert compact((0, 1), [(100, 0), (0, 8)], [], [set(), set()], [[32]]) == (8, {0, 1})
    rng = Random(0x50F01)
    cases = 0
    for n in range(1, 8):
        for word in labels(n):
            for sample in range(6):
                k = max(word)+1
                rates = [(rng.randrange(20), rng.randrange(20)) for _ in range(k)]
                touch = [{rng.randrange(3) for _ in range(rng.randrange(4))} for _ in rates]
                lines = [rng.randrange(6) for _ in range(3)]
                tree = [[rng.randrange(10) for _ in range(0, n, 2**(d+1))]
                        for d in range(1+sample%3)]
                instance = (word, rates, lines, touch, tree)
                assert compact(*instance) == exhaustive(*instance)
                cases += 1
    print("layouts", cases, "least_optima", cases, "negative_unary_witness", 1)


if __name__ == "__main__":
    check()
