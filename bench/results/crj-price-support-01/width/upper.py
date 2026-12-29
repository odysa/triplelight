"""Small deterministic checks of the cap-labelled network and frozen upper matrix."""

import itertools
import json
from collections import Counter, deque
from fractions import Fraction as Q
from math import isqrt


def require(ok, detail):
    if not ok:
        raise AssertionError(detail)


def band(k):
    return 1 << (k.bit_length() - 1)


def partitions(n):
    yield [(1 << n) - 1]
    yield [1 << i for i in range(n)]
    if n >= 3:
        even = sum(1 << i for i in range(0, n, 2))
        yield [even, ((1 << n) - 1) ^ even]


def instances():
    for n in (2, 3, 4, 8):
        pairs = list(itertools.product(range(n), repeat=2))
        if n == 2:
            graphs = [[pair for i, pair in enumerate(pairs) if mask >> i & 1]
                      for mask in range(1, 1 << len(pairs))]
        else:
            graphs = [pairs, [(i, j) for i, j in pairs if i <= j]]
            if n < 8:
                graphs.extend([[(i, j) for i, j in pairs if i == j],
                               [(i, j) for i, j in pairs if (j - i) % n < 2]])
        parts = list(partitions(n))
        for graph in graphs:
            for left, right in itertools.product(parts, repeat=2):
                if n == 8 and (len(left), len(right)) not in ((1, 2), (2, 1)):
                    continue
                yield n, graph, left + [mask << n for mask in right]


def covers(n, graph, cells):
    edges = [(1 << i) | (1 << (n + j)) for i, j in graph]
    for mask in range(1 << (2 * n)):
        if all(edge & mask for edge in edges):
            ms = [(mask & c).bit_count() for c in cells]
            yield mask, [sum(min(k, m) for m in ms) for k in range(1, n + 1)]


def prices(n):
    if n == 2:
        for prices_ in itertools.product(range(3), repeat=n):
            if any(prices_):
                yield prices_
    else:
        for i in range(n):
            yield [int(j == i) for j in range(n)]
        yield [1] * n
        yield list(range(1, n + 1))
        yield list(range(n, 0, -1))
        yield [7 if k == 1 else int(k == n) for k in range(1, n + 1)]


def maxflow_paths(n, graph, cells, price):
    """Integer augmentations including residual cancellation, then path decomposition."""
    src, sink = -1, -2
    cap = {}
    for c, mask in enumerate(cells):
        forward = mask < 1 << n
        for k, w in enumerate(price, 1):
            if not w:
                continue
            aux = c, k
            cap[(aux, sink) if forward else (src, aux)] = k * w
            for e in range(2 * n):
                if mask >> e & 1:
                    cap[(e, aux) if forward else (aux, e)] = w
    inf = sum(cap.values()) + 1
    for i, j in graph:
        cap[n + j, i] = inf
    adj = {}
    for u, v in cap:
        adj.setdefault(u, []).append(v)
        adj.setdefault(v, []).append(u)

    def find(data):
        parent = {src: None}
        todo = deque([src])
        while todo and sink not in parent:
            u = todo.popleft()
            for v in adj[u]:
                if v not in parent and data.get((u, v), 0) > 0:
                    parent[v] = u
                    todo.append(v)
        if sink not in parent:
            return None
        path = [sink]
        while path[-1] != src:
            path.append(parent[path[-1]])
        return path[::-1]

    residual = cap.copy()
    while path := find(residual):
        amount = min(residual[e] for e in itertools.pairwise(path))
        for u, v in itertools.pairwise(path):
            residual[u, v] -= amount
            residual[v, u] = residual.get((v, u), 0) + amount
    flow = {e: cap[e] - residual[e] for e in cap}
    while path := find(flow):
        amount = min(flow[e] for e in itertools.pairwise(path))
        for e in itertools.pairwise(path):
            flow[e] -= amount
        _, ra, b, f, fa, _ = path
        yield amount, ra, b, f, fa
    require(not any(flow.values()), "undecomposed flow")


def check_flows():
    stats = Counter()
    for n, graph, cells in instances():
        rows = list(covers(n, graph, cells))
        b = [min(col) for col in zip(*(row for _, row in rows))]
        stats["networks_before_pricing"] += 1
        stats["cover_rows_before_pricing"] += len(rows)
        for w in prices(n):
            stats["scalar_prices"] += 1
            norm = sum(x * y for x, y in zip(b, w))
            vals = [sum(x * y for x, y in zip(row, w)) for _, row in rows]
            D = min(vals)
            paths = list(maxflow_paths(n, graph, cells, w))
            require(sum(p[0] for p in paths) == D, ("mincut", n, graph, cells, w))
            T, W = Counter(), Counter()
            for k, x in enumerate(w, 1):
                W[band(k)] += x
            for mass, (_, rev), _, _, (_, fwd) in paths:
                T[band(fwd), band(rev)] += mass
            for (a, d), mass in T.items():
                stats["positive_band_pairs"] += 1
                lo, hi = sorted((a, d))
                require(mass <= 2 * norm or 2 * lo * mass**2 <= hi * norm**2,
                        ("band pair", T, norm))
                for k, floor in enumerate(b, 1):
                    unit = min(Q(min(k, 2 * v), 2 * v * W[v]) for v in (a, d))
                    require(floor >= mass * unit, ("payment", k, a, d))
                    stats["payment_comparisons"] += 1
            for (mask, row), val in zip(rows, vals):
                if val != D:
                    continue
                stats["optimal_covers"] += 1
                selected = Counter()
                for amount, ra, rev, fwd, fa in paths:
                    r = mask >> rev & 1
                    f = mask >> fwd & 1
                    require(r + f == 1, ("optimal edge", r, f))
                    selected[ra if r else fa] += amount
                for c, cmask in enumerate(cells):
                    m = (cmask & mask).bit_count()
                    for k, x in enumerate(w, 1):
                        require(selected[c, k] == x * min(m, k), ("saturation", c, k, w))
                        stats["selected_cap_budgets"] += 1
                for a in W:
                    part = sum(w[k - 1] * row[k - 1] for k in range(a, min(2*a, n+1)))
                    require(part >= W[a] * row[a - 1], "lower band charge")
                    lower_g = isqrt(a * 10**12) + isqrt((n * 10**12) // a)
                    require(part * 10**6 <= 5 * norm * lower_g, "upper band charge")
                    stats["band_bounds"] += 1
    return stats


def check_holes():
    stats = Counter()
    n = 3
    edges = list(itertools.product(range(n), repeat=2))
    for flags in range(1, 1 << len(edges)):
        raw = [e for i, e in enumerate(edges) if flags >> i & 1]
        complete = {(u, v) for i, j in raw for u in range(i+1) for v in range(j+1)}
        for f, b in itertools.product(range(1 << n), repeat=2):
            if not all((f >> i | b >> j) & 1 for i, j in complete):
                continue
            fp, bp = [next((i for i in range(n) if not (mask >> i & 1)), n)
                      for mask in (f, b)]
            require(all(i < fp or j < bp for i, j in raw), ("prefix", flags, f, b))
            stats["completed_covers"] += 1
            if f != (1 << fp) - 1 or b != (1 << bp) - 1:
                stats["shrunk_covers"] += 1
    return stats


def cost(row, k):
    return sum(min(m, k) * x for m, x in row.items())


def tangent(row, k, l):
    return sum((m if m <= l else k) * x for m, x in row.items())


def quantiles(a, n, weighted):
    B = cost(weighted, a)
    atoms = [(m, Q(a * weighted[m], 2 * B)) for m in range(a, 2*a)]
    unif = 1 - sum(p for _, p in atoms)
    require(unif >= Q(1, 2), "density")
    yield Q(a)
    for i in range(1, n):
        t, before = Q(i, n), Q(0)
        for m, p in atoms:
            left = before + unif * Q(m-a, a)
            if t <= left:
                yield a + (t - before) * a / unif
                break
            if t <= left + p:
                yield Q(m)
                break
            before += p
        else:
            yield a + (t - before) * a / unif
    yield Q(2*a)


def check_knots():
    stats = Counter()
    for r in (1, 3, 7, 14, 24, 31, 47):
        rows = [{1: 1}, {r: 1000}, {(r+1)//2: 50, r: 1},
                {m: (m * m + 2) % 7 + 1 for m in range(1, r+1)}]
        floors = [0] + [min(cost(row, k) for row in rows) for k in range(1, r+1)]
        bands = sorted({band(k) for k in range(1, r+1)})
        central = bands[1:-1] or bands
        for row in rows:
            normalized = 2 * sum(Q(cost(row, a), floors[a]) for a in central)
            for k in range(1, r+1):
                if band(k) in central:
                    require(floors[k] * normalized >= cost(row, k), "central")
                    stats["central_caps"] += 1
        for weights in ((1, 0, 0, 0), (0, 1, 0, 0), (1, 1, 1, 1), (19, 1, 7, 2)):
            weighted = Counter()
            for x, row in zip(weights, rows):
                for m, count in row.items():
                    weighted[m] += x * count
            for a, n in itertools.product(bands, (1, 2, 3, 7, 16)):
                knots = list(quantiles(a, n, weighted))
                B = cost(weighted, a)
                for l, u in itertools.pairwise(knots):
                    require(l <= u, "knot order")
                    if l == u:
                        stats["repeated_knots"] += 1
                        continue
                    interior = sum(x for m, x in weighted.items() if l < m < u)
                    require((u-l) * interior * n**2 <= B, ("AM-GM", a, l, u, n))
                    stats["positive_intervals"] += 1
                for k in range(a, min(2*a, r+1)):
                    l, = [l for l, u in itertools.pairwise(knots) if l <= k < u]
                    extra = 0
                    for x, row in zip(weights, rows):
                        gap = tangent(row, k, l) - cost(row, k)
                        require(gap >= 0, "pointwise tangent")
                        extra += x * gap
                        stats["pointwise_tangents"] += 1
                    require(n**2 * extra <= B, ("frozen average", a, n, k))
                    stats["weighted_caps"] += 1
                    stats["strict_inflations"] += int(extra > 0)
    # The implication U <= L is only true in expectation for the chosen lottery.
    knots = list(quantiles(16, 2, Counter({1: 99, 17: 1})))
    extra = tangent({17: 1}, 23, knots[0]) - cost({17: 1}, 23)
    require(knots == [16, Q(2504, 107), 32] and extra == 6 > Q(16, 4), "rare-row witness")
    require(extra * 4 <= cost({1: 99, 17: 1}, 16), "rare-row average")
    stats["rare_row_gap_minus_allowance"] = extra - 16 // 4
    return stats


def check_relative():
    """Twelve equiprobable threshold intervals, three bins, one cell in each role."""
    stats = Counter()
    patterns = ((12, 12, 9, 8, 4, 1), (12, 11, 10, 7, 3, 0), (12, 8, 8, 4, 4, 4),
                (12, 12, 12, 1, 1, 1), (12, 0, 0, 0, 0, 0))
    marks = [1, 1, 3, 3, 3, 3]
    h = max(1 - Q(a, k) for k, a in enumerate(marks, 1))
    n = 3
    for xf, xb in itertools.product(patterns, repeat=2):
        counts = [[sum(x > t for x in xf) for t in range(12)],
                  [sum(x >= 12-t for x in xb) for t in range(12)]]
        costs = [[sum(min(k, role[t]) for role in counts) for t in range(12)]
                 for k in range(1, 7)]
        for S in itertools.product(range(4), range(4, 8), range(8, 12)):
            if any(4 * sum(costs[k-1][t] for t in S) != sum(costs[k-1])
                   for k in set(marks)):
                continue
            stats["moment_laws"] += 1
            for w in prices(6):
                D = [sum(x * col[t] for x, col in zip(w, costs)) for t in range(12)]
                d = min(D[t] for t in S)
                tails = [0] * 12
                for role in counts:
                    L = [sum(x * (min(k, m) - min(marks[k-1], m))
                             for k, x in enumerate(w, 1)) for m in role]
                    J = [min(v, h*d) for v in L]
                    error = abs(4 * sum(J[t] for t in S) - sum(J))
                    require(error <= 12*h*d/n, ("clipped role", J, S))
                    for t in S:
                        tails[t] += L[t] - J[t]
                require(all(tails[t] <= h * (D[t] - d) for t in S), "clipped excess")
                require(d * (1 - 2*h/n) <= Q(sum(D), 12), "relative minimax premise")
                stats["scalar_tests"] += 1
                stats["positive_selected_excesses"] += int(any(tails))
    require(stats["positive_selected_excesses"] > 0, "clipping branch untested")
    # With one mark and four equal bins, an early sample overstates the long tail.
    curve = [17] + [1] * 31
    raw = Q(sum(curve[::8]), 4)
    limit = Q(sum(curve), 32) / (1 - 2 * Q(16, 17) / 4)
    require(min(curve[::8]) <= limit < raw, "quadrature needs reweighting")
    stats["raw_quadrature"] = str(raw)
    stats["target_upper_bound"] = str(limit)
    return stats


def constants():
    require(19**6 < 2 * 17**6 and 13**4 < 2 * 11**4, "geometric series")
    # Round each summand up and the target down to check the geometric bound.
    scale = 10**10
    total = scale
    for h in range(65):
        if h:
            target = (1 << (h-1)) * scale**2
            total += max(2 * scale, 1 + isqrt(target - 1))
        require(2 * total <= 5 * isqrt((1 << h) * scale**2), ("rank band sum", h))
    c = Q(1,4) + Q(475,1024) + Q(8450,65536)
    require(c < Q(7,8), "additive slack")
    require(1 + 2 * (16 * 19 + 66) == 741, "rank budget")
    return {"total_error_coefficient": str(c), "rank_coefficient": 741}


if __name__ == "__main__":
    print(json.dumps({"constants": constants(), "flow": check_flows(),
                      "holes": check_holes(), "knots": check_knots(),
                      "relative": check_relative()},
                     indent=2, sort_keys=True))
