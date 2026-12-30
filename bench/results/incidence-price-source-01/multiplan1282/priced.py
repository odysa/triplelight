"""Reference optimizer for exact nonadaptive linear aggregates on one relation.

Indices are zero based in input order. Only lists in rows and cols are paid.
Large rank-one instances use the banded planner in plan.py instead.
"""
from collections import deque
from dataclasses import dataclass
from itertools import product


def _require(ok, reason):
    if not ok:
        raise ValueError(reason)


def _axis(seq):
    values = tuple(seq)
    _require(all(type(v) is int and v >= 0 for v in values), "nonnegative integers required")
    return values


def _axes(rows, cols, row_cost, col_cost):
    r, c, x, y = map(_axis, (rows, cols, row_cost, col_cost))
    _require(len(r) == len(x) and len(c) == len(y), "cost dimensions")
    _require(sum(r) == sum(c), "different total degrees")
    _require(max(c, default=0) <= len(r) and max(r, default=0) <= len(c), "degree bound")
    return r, c, x, y


def _values(values):
    out = [(v,) if type(v) is int else tuple(v) for v in values]
    _require(all(v and all(type(x) is int for x in v) for v in out), "integral scores required")
    _require(len({len(v) for v in out}) <= 1, "inconsistent dimension")
    return out


@dataclass(frozen=True)
class _Part:
    # R and C are the free axes. u and v are their unread subsets.
    R: tuple
    C: tuple
    u: frozenset
    v: frozenset
    mode: str
    price: int


@dataclass(frozen=True)
class Plan:
    rows: tuple
    cols: tuple
    price: int
    parts: tuple


def _blocks(r, c):
    """Nonincreasing rows. Each item has a disjoint pair of free axes."""
    order = sorted(range(len(r)), key=lambda i: -r[i])
    diff = [0] * (len(order) + 1)
    for d in c:
        diff[d] += 1
    alive = len(c)
    slack = s = 0
    cuts = []
    for k, i in enumerate(order, 1):
        alive -= diff[k-1]
        slack += alive - r[i]
        _require(slack >= 0, "infeasible margins")
        if slack == 1 and k < len(r) and r[i] > r[order[k]]:
            cuts.append(k)
        if slack:
            continue
        if k-s > 1:
            C = tuple(j for j, d in enumerate(c) if s < d < k)
            yield tuple(order[s:k]), C, tuple(q-s for q in cuts), s
        s, cuts = k, []
    _require(s == len(r), "unfinished margins")


def _optimize(axes, additive):
    r, c, x, y = axes
    parts = []
    for R, C, cuts, s in _blocks(r, c):
        def candidate(u, v, mode):
            u, v = frozenset(u), frozenset(v)
            price = sum(x[i] for i in R if i not in u) + sum(y[j] for j in C if j not in v)
            return _Part(R, C, u, v, mode, price)

        best = min(candidate((), C, "add"), candidate(R, (), "add"), key=lambda p: p.price)
        for u, v in additive(R, C, x, y):
            now = candidate(u, v, "add")
            if now.price < best.price:
                best = now
            if not best.price:
                break
        for k in cuts:
            for mode, left, right in (
                ("low", R[k:], (j for j in C if c[j] <= k+s)),
                ("high", R[:k], (j for j in C if c[j] >= k+s)),
            ):
                now = candidate(left, right, mode)
                if now.price < best.price:
                    best = now
        parts.append(best)
    rows = tuple(sorted(i for a in parts for i in a.R if i not in a.u))
    cols = tuple(sorted(j for a in parts for j in a.C if j not in a.v))
    return Plan(rows, cols, sum(p.price for p in parts), tuple(parts))


def _independent(R, C, x, y, conflicts=(), groups=()):
    """Complement a minimum-weight bipartite vertex cover via residual reachability."""
    offset = len(x)
    source, sink = -1, -2
    graph = {source: {}, sink: {}}

    def edge(a, b, cap):
        graph.setdefault(a, {})[b] = cap
        graph.setdefault(b, {})[a] = 0

    bound = 1 + sum(x[i] for i in R) + sum(y[j] for j in C)
    for i in R:
        edge(source, i, x[i])
    for j in C:
        edge(offset+j, sink, y[j])
    for i, j in conflicts:
        edge(i, offset+j, bound)
    # A shared internal node encodes every edge of one complete biclique.
    for k, (left, right) in enumerate(groups):
        node = -3-k
        for i in left:
            edge(i, node, bound)
        for j in right:
            edge(node, offset+j, bound)
    while True:
        queue = deque([source])
        parent = {source: None}
        while queue and sink not in parent:
            a = queue.popleft()
            for b, cap in graph[a].items():
                if cap and b not in parent:
                    queue.append(b)
                    parent[b] = a
        if sink not in parent:
            return {i for i in R if i in parent}, {j for j in C if offset+j not in parent}
        b, size = sink, bound
        path = []
        while b != source:
            a = parent[b]
            size = min(size, graph[a][b])
            path.append((a, b))
            b = a
        for a, b in path:
            graph[a][b] -= size
            graph[b][a] += size


def matrix(rows, cols, row_cost, col_cost, weights):
    """Minimize list cost for an arbitrary explicit matrix of integers or integer vectors."""
    axes = _axes(rows, cols, row_cost, col_cost)
    m, n = len(axes[0]), len(axes[1])
    _require(len(weights) == m and all(len(a) == n for a in weights), "weight dimensions")
    flat = _values(v for row in weights for v in row)
    w = [flat[i*n:(i+1)*n] for i in range(m)]

    def choices(R, C, x, y):
        for a, b in product(R, C):
            def conflicts():
                for i, j in product(R, C):
                    items = zip(w[i][j], w[a][b], w[i][b], w[a][j], strict=True)
                    if any(p+q != s+t for p, q, s, t in items):
                        yield i, j

            u, v = _independent(R, C, x, y, conflicts())
            yield u | {a}, v | {b}

    return _optimize(axes, choices)


def _class(ids, values, cost, mask):
    groups = {}
    for i in ids:
        key = tuple(z for k, z in enumerate(values[i]) if mask & (1 << k))
        groups.setdefault(key, []).append(i)
    return max(groups.values(), key=lambda g: sum(cost[i] for i in g))


def _pivots(R, C, x, y, left, right, d):
    def differences(ids, values, pivot, k):
        return (i for i in ids if values[i][k] != values[pivot][k])

    for a, b in product(R, C):
        groups = ((differences(R, left, a, k), differences(C, right, b, k))
                  for k in range(d))
        u, v = _independent(R, C, x, y, groups=groups)
        yield u | {a}, v | {b}


def batch(rows, cols, row_cost, col_cost, left, right, *, engine="auto"):
    """Plan the vector of separate rank-one aggregates without forming its score matrix."""
    axes = _axes(rows, cols, row_cost, col_cost)
    m, n = len(axes[0]), len(axes[1])
    _require(len(left) == m and len(right) == n, "message dimensions")
    _require(engine in ("auto", "cuts", "splits"), "unknown planning engine")
    labels = _values((*left, *right))
    a, b = labels[:m], labels[m:]
    d = len(labels[0]) if labels else 0

    def choices(R, C, x, y):
        if engine == "cuts" or (engine == "auto" and d > (len(R)*len(C)).bit_length()+2):
            yield from _pivots(R, C, x, y, a, b, d)
        else:
            for mask in range(1 << d):
                yield _class(R, a, x, mask), _class(C, b, y, ~mask)

    return _optimize(axes, choices)
