"""A fixed-price rooted family requiring quadratically many equiprobable draws."""

from collections import Counter
from fractions import Fraction
from functools import partial
from itertools import count, product
from math import gcd, lcm

from game import robust, cost

from arithmetic import determinant
from cuts import dot, require, sub
from chain import Affine, solve
from bench.vldb.crj.prefixes.flow import verify
from moves import ledger


def add(*rows):
    return tuple(map(sum, zip(*rows, strict=True)))


def scale(d, row):
    return tuple(d * x for x in row)


def padding(j):
    return 3 * j + 3, 21 * j - 39, 36 * j + 36


def graph(j):
    """Three independent complete bipartite demand sets on a DAG."""
    t = 5 * j
    edges, keys = [], []
    fresh = count()

    def path(n):
        nodes = [next(fresh) for _ in range(n)]
        edges.extend(zip(nodes, nodes[1:]))
        return nodes

    def tail(events):
        nodes = path((events + 1) // 2)
        if events % 2 == 0:
            edges.append((nodes[0], nodes[2]))
        return nodes[0]

    def before(events, dest):
        """New private cells before dest. Two events per new vertex plus an optional chord."""
        nodes = path(events // 2)
        edges.append((nodes[-1], dest))
        if events % 2:
            edges.append((nodes[0], (nodes + [dest])[2]))
        return nodes[0]

    def reverse(events):
        require(events % 2 == 1, "private reverse length")
        return path((events + 1) // 2)[-1]

    def block(pairs, triples, private):
        all_three = tail(triples)
        first_two = before(pairs, all_three)
        sources = [before(2, node) for node in (first_two, first_two, all_three)]
        targets = [reverse(n) for n in private]
        keys.extend(product(sources, targets))

    block(9 * t, 3, (3, 11 * t + 7))
    block(9, 3 * t, (4 * t + 17,))
    a, b, c = padding(j)
    pair, trio = tail(b), tail(c)
    forced = [before(a - 8, pair), before(2, pair)] + [before(2, trio) for _ in range(3)]
    end = reverse(a + 2 * b + 3 * c + 2)
    keys.extend((s, end) for s in forced)
    vertices = {v for pair in edges for v in pair}
    require(
        len(vertices) == 174 * j + 45 and len(set(edges)) == len(edges) == 174 * j + 41, "graph size"
    )
    require(len(keys) == 14 and all({s, v} <= vertices for s, v in keys), "14 rooted demands")
    # Every query connects separate components. Assert acyclicity and separation.
    parent = {v: v for v in vertices}

    def root(v):
        while parent[v] != v:
            v = parent[v]
        return v

    incoming = Counter(v for _, v in edges)
    for u, v in edges:
        parent[root(u)] = root(v)
    require(all(root(s) != root(t) for s, t in keys), "connected demand")
    outgoing = {u: [] for u in vertices}
    for u, v in edges:
        outgoing[u].append(v)
    queue = [v for v in vertices if not incoming[v]]
    for u in queue:
        for v in outgoing[u]:
            incoming[v] -= 1
            if not incoming[v]:
                queue.append(v)
    require(len(queue) == len(vertices), "cyclic witness")
    return edges, keys


def parameters(j):
    require(j >= 4 and j % 2 == 0 and j % 3 != 2, "parameter domain")
    t = 5 * j
    period = t * t - 1
    weights = (7, 1, 1)
    a, b, c = padding(j)
    require(a >= 10 and min(b, c) > 0, "invalid padding")
    origin = add(
        (12 * t + 24, 24 * t + 36, 27 * t + 39), (a + b + c, a + 2 * b + 2 * c, a + 2 * b + 3 * c)
    )
    x = (2 * t + 1, -7 * t - 2, -7 * t - 5)
    y = (t + 2, -2 * t - 7, -5 * t - 7)
    require(gcd(*x) == gcd(*y) == 1 and dot(weights, x) == dot(weights, y) == 0, "primitive ties")
    require(determinant((x[:2], y[:2])) == 3 * period, "joint index")
    require(all(gcd(r, s) == 1 for r, s in zip(x, y, strict=True)), "nontrivial scalar period")
    points = (origin, add(origin, x), add(origin, y), add(origin, x, y))
    g = (10 * j + 2, 16 * j + 2, 19 * j + 5)
    floors = scale(12, g)
    target = scale(13, g)
    require(tuple(map(min, zip(*points, strict=True))) == floors, "robust floors")
    r, s = 3 * j + 1, 4 * j
    u, v = t * r - s, t * s - r
    require(gcd(u, period) == 1, "reducible marginal")
    copies = (0, period - v, period - u, u + v - period)
    require(sum(copies) == period and min(copies) == 0, "invalid lottery")
    total = add(*(scale(q, row) for q, row in zip(copies, points, strict=True)))
    require(total == scale(period, target), "draw certificate")
    require(Affine(origin, (x, y)).period(target) == period, "joint period")
    return weights, points, floors, target, x, y, copies


def certify(j, prices, best, floors, wanted, streams, net, labels, complete):
    weights, points, minimum, target, x, y, copies = parameters(j)
    period = sum(copies)
    require(tuple(k for k, _ in prices) == (1, 2, 11), "root width")
    require(len(wanted) == 4 and set(wanted.values()) == set(points), "direct switch vectors")
    require(minimum == floors and best == dot(weights, target), "dual equality")
    all_cells = Counter(cell for walk in streams.values() for cell in walk.cells)
    require(max(all_cells.values()) == 3, "unpaid caps not saturated")
    origin, steps = ledger(net, labels, 2, prices)
    require(origin == points[0] and set(steps) == {x, y}, "joint generators")
    require(Affine(origin, steps).period(target) == period, "period from raw moves")
    require(Fraction(best, dot(weights, floors)) == Fraction(13, 12), "wrong ratio")
    # Recover a second optimum by column generation on the complete BFS.
    result = robust(lambda w: complete.optimize(w, None)[1], 11)
    require(result["value"] == "13/12" and result["dual"] == prices, "price game optimum")
    support = [(h, Fraction(q)) for h, q in result["support"]]
    require(lcm(*(q.denominator for _, q in support)) == period, "price game denominator")
    for k, want in zip((1, 2, 11), target, strict=True):
        require(sum(cost(h, k) * q for h, q in support) == want, "price game mean")
    # All coordinates above two coincide. Give every one a positive price.
    full_prices = tuple(enumerate((63, 9, *([1] * 9)), 1))
    _, expanded = solve(net, full_prices, verify)

    def elevate(row):
        return (*row[:2], *([row[2]] * 9))

    require(
        expanded.origin == elevate(origin)
        and {m for m in expanded.steps if any(m)} == {elevate(x), elevate(y)},
        "all-positive price",
    )
    require(expanded.period(elevate(target)) == period, "all-positive period")
    # Every pair of marginal counts in [0,D]^2 can be assigned to D draws.
    # Fixing the first count leaves at most one possible second count by cap one.
    feasible = []
    displacement = sub(target, origin)
    for draws in range(1, period + 1):
        for i in range(draws + 1):
            q, residue = divmod(draws * displacement[0] - i * x[0], y[0])
            if residue or q < 0 or q > draws:
                continue
            if add(scale(i, x), scale(q, y)) == scale(draws, displacement):
                feasible.append((draws, i, q))
    require(
        feasible == [(period, copies[1] + copies[3], copies[2] + copies[3])], "all smaller draw counts"
    )


def instances(test):
    report = {}
    for j in (4, 6):
        weights, points, floors, target, x, y, copies = parameters(j)
        edges, keys = graph(j)
        rank, _ = test(edges, keys, weights, meeting=False, certify=partial(certify, j))
        require(rank == 2, "rank two")
        report[str(j)] = dict(
            floors=floors,
            target=target,
            origin=points[0],
            steps=[x, y],
            dual_weights=weights,
            factor="13/12",
            copies=copies,
            vertices=len({v for pair in edges + keys for v in pair}),
            arcs=len(edges),
            independent_periods=[1, 1, 1],
            minimum_draws=sum(copies),
            game_solver_denominator=sum(copies),
        )
    checked = 0
    for j in range(4, 1001, 2):
        if j % 3 != 2:
            parameters(j)
            checked += 1
    return dict(rooted=report, formula_cases=checked)
