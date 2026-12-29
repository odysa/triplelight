"""Explicit BFS, complete prefix products and independent weighted cost checks."""

from collections import Counter, defaultdict
from fractions import Fraction as Q
from itertools import product
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[2])]
from bench.vldb.crj.oracle.graph import Graph
from inspect_price import Inspector as PriceInspector, commitment
from game import robust


class Inspector(PriceInspector):
    """Capture only the most recent plan, for independent enumeration."""

    def verify(self, plan):
        super().verify(plan)
        self.plans = {commitment(plan): plan}


class Walk:
    def __init__(self, v, adj, role):
        queue = [v]
        self.first = {}
        self.events = []
        self.cells = []
        for u in queue:
            prev = None
            for w in sorted(adj[u]) + [None]:
                self.cells.append((role, u, prev))
                self.events.append(w)
                if w is not None:
                    self.first.setdefault(w, len(self.events))
                    if w not in queue:
                        queue.append(w)
                prev = w
        assert len(self.cells) == len(set(self.cells))


def trace(edges, keys, plus, inverse, meeting):
    fwd, rev = defaultdict(set), defaultdict(set)
    for x, y in edges:
        if inverse:
            x, y = y, x
        fwd[x].add(y)
        rev[y].add(x)
    streams = {}
    zero = []
    for s, t in keys:
        if not plus and s == t:
            zero.append([s, t, True])
            continue
        for side, root, adj in [("f", s, fwd), ("r", t, rev)]:
            if (side, root) not in streams:
                streams[side, root] = Walk(root, adj, side)

    def answer(s, t, i, j):
        a, b = streams["f", s], streams["r", t]
        if a.first.get(t, i + 1) <= i:
            return "forward"
        if b.first.get(s, j + 1) <= j:
            return "reverse"
        if meeting and any(p <= i and b.first.get(x, j + 1) <= j for x, p in a.first.items()):
            return "meet"
        if i == len(a.events) or j == len(b.events):
            return "exhaust"
        return None

    pos = Counter()
    events = []
    decisions = [[0, s, t, "zero", v] for s, t, v in zero]
    rounds = 0
    constraints = []
    order = list(streams)
    spans = [range(len(streams[root].events) + 1) for root in order]
    for s, t in keys:
        if not plus and s == t:
            continue
        a, b = ("f", s), ("r", t)
        left, right = order.index(a), order.index(b)
        mat = [[bool(answer(s, t, i, j)) for j in spans[right]] for i in spans[left]]
        constraints.append((left, right, mat))
        while (rule := answer(s, t, pos[a], pos[b])) is None:
            rounds += 1
            for root in (a, b):
                data = streams[root].events
                vertex = data[pos[root]]
                pos[root] += 1
                events.append([rounds, s, t, *root, pos[root], vertex, pos[root] == len(data)])
        decisions.append([rounds, s, t, rule, rule != "exhaust"])
    tape = dict(
        v=1,
        events=events,
        decisions=decisions,
        zero=zero,
        pairs=keys,
        plus=plus,
        inverse=inverse,
        strategy="meeting" if meeting else "paired",
        predicate_known=True,
    )
    old = dict(
        rounds=rounds, pairs=len(keys), events=len(events), edges=sum(q[-2] is not None for q in events)
    )
    return streams, tape, old, spans, constraints


def all_curves(streams, spans, constraints):
    index = {}
    masks = []
    for s in streams.values():
        row = [0]
        for cell in s.cells:
            row.append(row[-1] | (1 << index.setdefault(cell, len(index))))
        masks.append(row)
    width = max(sum(root[0] == k for root in streams) for k in "fr")
    work = ok = 0
    patterns = set()
    for lengths in product(*spans):
        work += 1
        if not all(mat[lengths[a]][lengths[b]] for a, b, mat in constraints):
            continue
        ok += 1
        # Layer j counts cells with multiplicity at least j+1.
        layers = [0] * width
        for row, n in zip(masks, lengths):
            cover = row[n]
            for j in range(width):
                cover, layers[j] = cover & layers[j], cover | layers[j]
                if not cover:
                    break
            assert not cover
        counts = tuple(m.bit_count() for m in layers)
        assert sum(counts) == sum(lengths)
        patterns.add(tuple(sum(counts[: i + 1]) for i in range(width)))
    return patterns, work, ok


def value(row, weights):
    return sum(row[k - 1] * w for k, w in weights)


def vector(curve, r):
    return tuple(sum(min(j, m) * n for m, n in curve) for j in range(1, r + 1))


def direct_support(result, patterns, r, all_caps):
    val = Q(result["value"])
    allocations = [(vector(curve, r), Q(p)) for curve, p in result["support"]]
    assert all(row in patterns and p > 0 for row, p in allocations)
    assert sum(p for _, p in allocations) == 1
    floors = tuple(map(min, zip(*patterns)))
    observed = [sum(row[i] * p for row, p in allocations) / floors[i] for i in range(r)]
    assert max(observed if all_caps else (observed[0], observed[-1])) == val
    weights = result["dual"]
    assert all(w > 0 and (all_caps or t in (1, r)) for t, w in weights)
    assert min(value(row, weights) for row in patterns) == val * value(floors, weights)
    return val


def inspect(edges, keys, plus, inverse, meeting, counts):
    streams, tape, old, spans, constraints = trace(edges, keys, plus, inverse, meeting)
    if not streams:
        counts["zero_skipped"] += 1
        return None
    r = max(sum(root[0] == k for root in streams) for k in "fr")
    patterns, work, ok = all_curves(streams, spans, constraints)
    counts.update(instances=1, all_vectors=work, feasible_vectors=ok)
    vertices = {v for pair in edges + keys for v in pair}
    inspector = Inspector(Graph(vertices, edges), tape, old, None)
    seen = {}

    def query(weights):
        if weights in seen:
            return seen[weights]
        curve = inspector(weights)
        got = vector(curve, r)
        assert got in patterns
        target = min(value(row, weights) for row in patterns)
        assert value(got, weights) == target
        receipt = inspector.work[-1]
        lengths = inspector.plans[receipt["plan"]]
        sizes = [lengths[root] for root in streams]
        assert all(mat[sizes[a]][sizes[b]] for a, b, mat in constraints)
        counts_by_cell = Counter(c for root, n in lengths.items() for c in streams[root].cells[:n])
        assert curve == tuple(sorted(Counter(counts_by_cell.values()).items()))
        steps = receipt["steps"]
        assert all(st["lower"] <= target for st in steps)
        assert all(st["pending"] > 0 for st in steps[:-1]) and steps[-1]["pending"] == 0
        assert steps[-1]["lower"] == target
        counts.update(
            prices=1, steps=len(steps), wide_prices=int(steps[-1]["wide"]), extra_steps=len(steps) - 1
        )
        seen[weights] = curve
        return curve

    a = direct_support(robust(query, r, all_caps=False), patterns, r, False)
    b = direct_support(robust(query, r), patterns, r, True)
    for k in range(1, r + 1):
        query(((k, 1),))
    query(tuple((k, 1 + k * k) for k in range(1, r + 1)))
    query(tuple((k, 2**75 + k) for k in range(1, r + 1)))
    assert a <= b and (2 * b - 1) ** 2 <= r
    if a < b:
        counts["strict_gap"] += 1
    return a, b


def tiny():
    counts = Counter()
    arcs = list(product(range(2), repeat=2))
    sets = [[uv for j, uv in enumerate(arcs) if mask >> j & 1] for mask in range(16)]
    for edges, keys, plus, inv, meeting in product(
        sets, sets[1:], [False, True], [False, True], [False, True]
    ):
        inspect(edges, keys, plus, inv, meeting, counts)
    return counts


def gap():
    # Pair share five cells. Third forward stream has five separate cells.
    # All reverse streams buy four private cells and then share three.
    edges = [(1, 4), (2, 4), (4, 5), (5, 6), (3, 7), (7, 8), (9, 10)]
    for t in [11, 12, 13]:
        edges.extend([(10, t + 10), (t + 10, t)])
    keys = list(product([1, 2, 3], [11, 12, 13]))
    counts = Counter()
    for inverse, meeting in product([True, False], repeat=2):
        arcs = [(v, u) for u, v in edges] if inverse else edges
        first, second = inspect(arcs, keys, True, inverse, meeting, counts)
        assert first == 1 and second == Q(57, 55)
    return counts


if __name__ == "__main__":
    print(json.dumps(tiny(), sort_keys=True), flush=True)
    print(json.dumps(gap(), sort_keys=True), flush=True)
