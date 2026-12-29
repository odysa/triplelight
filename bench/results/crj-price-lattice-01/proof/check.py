"""Compare the chain with exhaustive cuts, full prefix products and rooted examples."""

from collections import Counter
from fractions import Fraction
from itertools import combinations, combinations_with_replacement, count, product
import json
from pathlib import Path
from random import Random
import sys

HERE = Path(__file__).resolve().parent
GAME = HERE.parents[1] / "crj-price-game-01"
sys.path[:0] = [str(HERE), str(GAME), str(GAME.parents[2])]
from bench.vldb.crj.oracle.cut import Certificate, _Flow
from bench.vldb.crj.oracle.graph import Graph, offline
from bench.vldb.crj.prefixes.flow import verify
from capflow import Network
from weighted import check_periods, check_witness
from chain import Affine, _chain, basis, require, residual_face, solve, subtract


def expect_failure(fn, error=ValueError):
    try:
        fn()
    except error:
        return
    raise AssertionError("expected rejection")


def costs(streams, lengths, caps):
    hits = Counter(cell for key, n in lengths.items() for cell in streams[key][:n])
    return tuple(sum(min(k, n) for n in hits.values()) for k in caps)


def bits(mask, n):
    return tuple((mask >> j) & 1 for j in range(n))


def closed(face):
    for mask in range(1 << len(face.requires)):
        if face.close(mask) == mask:
            yield mask


def residual_tests(rng):
    counts = Counter()
    for n in range(2, 10):
        for _ in range(40):
            graph = _Flow()
            for _ in range(n):
                graph.node()
            arcs = []
            for _ in range(rng.randrange(4 * n + 1)):
                u, v = rng.sample(range(n), 2)
                w = rng.randrange(6)
                arcs.append((u, v, w))
                graph.arc(u, v, w)
            stop = rng.randint(2, n)
            table = {}
            for free in product((0, 1), repeat=n-2):
                side = (1, 0, *free)
                table[side] = sum(w for u, v, w in arcs if side[u] and not side[v])
            value = min(table.values())
            require(graph.cut(0, 1)[0] == value, "incorrect flow")
            face = residual_face(graph, graph.capacity, stop)
            projected = set()
            for mask in closed(face):
                side = (*bits(mask, len(face.requires)), 1, 0)
                projected.add(tuple(side[b] for b in face.blocks))
            require(projected == {s[:stop] for s, v in table.items() if v == value}, "projection")
            counts.update(graphs=1, cuts=len(table), projections=len(projected))
    return counts


def random_network(rng, rep):
    r = rng.randint(2, 3)
    size = rng.randint(1, 3)
    streams = {(role, i): [(role, j, rng.randrange(2)) for j in range(size)]
               for role in "fr" for i in range(r)}
    points = {}
    for i, j in product(range(r), repeat=2):
        if rep % 4 == 0:
            if i == j:
                points[i, j] = [(size, 0), (0, size)]
        elif i == j or rng.randrange(3) == 0:
            x, y = rng.randint(1, size), rng.randint(1, size)
            points[i, j] = [(x, 0), (0, y)]
            points[i, j].extend((a, b) for a in range(1, x) for b in range(1, y) if rng.randrange(2))
    demands = {pair: Certificate.witnesses(p[0][0], p[1][1], p[2:]) for pair, p in points.items()}
    network = Network(streams, demands)
    feasible = []
    for lengths in product(range(size+1), repeat=2*r):
        if all(any(lengths[i] >= a and lengths[r+j] >= b for a, b in opts)
               for (i, j), opts in points.items()):
            plan = dict(zip(streams, lengths, strict=True))
            feasible.append((plan, costs(streams, plan, range(1, r+1))))
    return r, network, feasible, (size+1)**(2*r)


def check_schedule(face, net, affine, caps, paid, rows, masks):
    draws = len(masks)
    heights = tuple(sum(mask >> j & 1 for mask in masks) for j in range(len(face.requires)))
    upper = tuple(map(sum, zip(*(rows[m] for m in masks), strict=True)))
    actual = [0] * len(caps)
    seen = [0] * len(heights)
    total = 0
    for mask, copies in face.schedule(draws, heights):
        total += copies
        row = costs(net.streams, face.lengths(net, mask), caps)
        for j, c in enumerate(row):
            actual[j] += copies * c
        for j, hit in enumerate(bits(mask, len(heights))):
            seen[j] += copies * hit
    require(total == draws and tuple(seen) == heights, "threshold frequencies")
    require(face.totals(net, caps, draws, heights) == tuple(actual), "Top-k totals")
    require(all(a <= b for a, b in zip(actual, upper, strict=True)), "uncrossing increased a cap")
    tight = tuple(upper[k-1] for k in paid)
    require(affine.totals(draws, heights) == tight == tuple(actual[k-1] for k in paid), "price totals")
    return tuple(actual) != upper


def prices_test(rng):
    counts = Counter()
    for rep in range(240):
        r, net, feasible, examined = random_network(rng, rep)
        counts.update(instances=1, prefixes=examined, feasible=len(feasible))
        caps = tuple(range(1, r+1))
        for prices in (((r, 1),), ((1, 1),), ((1, 1), (r, 1)),
                       tuple((k, rng.randint(1, 3)) for k in caps)):
            def score(row):
                return sum(w * row[k-1] for k, w in prices)

            minimum = min(score(row) for _, row in feasible)
            optima = [(p, row) for p, row in feasible if score(row) == minimum]
            paid = tuple(k for k, _ in prices)
            face, affine = solve(net, prices, verify)
            all_steps = _chain(net, face, caps)
            f = len(face.requires)
            rows = {}
            active_differences = set()
            modular = set(caps)
            for plan, row in optima:
                trimmed, mask = {}, 0
                for root, chain in net.marks.items():
                    trimmed[root] = max((n for n in chain if n <= plan[root]), default=0)
                    for n, v in chain.items():
                        i = face.blocks[v]
                        if i >= 0 and (n <= plan[root]) == (root[0] == "r"):
                            mask |= 1 << i
                mask = face.close(mask)
                require(face.lengths(net, mask) == trimmed, "lost optimal projection")
                cur = rows[mask] = costs(net.streams, trimmed, caps)
                selected = tuple(row[k-1] for k in paid)
                require(tuple(cur[k-1] for k in paid) == selected, "lost paid coordinate")
                if r in paid:
                    require(plan == trimmed, "omitted optimal position")
                require(affine.totals(1, bits(mask, f)) == selected, "nonintegral reconstruction")
                active_differences.add(subtract(selected, affine.origin))
                predicted = all_steps.totals(1, bits(mask, f))
                modular.difference_update(k for k in caps if predicted[k-1] != cur[k-1])
            require(face.modular(net, caps) == modular and set(paid) <= modular, "modularity test")
            require(basis(affine.steps) == basis(active_differences), "different integer lattices")
            # Both ends of every chain step must occur among the exhaustive optima.
            raw = {tuple(row[k-1] for k in paid) for _, row in optima}
            for i in range(f+1):
                mask = (1 << i) - 1
                vector = costs(net.streams, face.lengths(net, mask), paid)
                require(vector in raw and vector == affine.totals(1, bits(mask, f)), "invalid chain")
            counts.update(prices=1, optima=len(optima), chain_points=f+1,
                          nonlinear_faces=int(len(modular) < len(caps)), variable=int(len(raw)>1))
            selected = sorted(rows)
            samples = [tuple(rng.choices(selected, k=3)) for _ in range(3)]
            if len(selected) <= 8:
                samples.extend(combinations_with_replacement(selected, 2))
            for masks in samples:
                improved = check_schedule(face, net, affine, caps, paid, rows, masks)
                counts.update(schedules=1, improved=int(improved))
            if f <= 5:
                # Independent equality of two-draw paid vectors with all integer heights.
                pairs = {tuple(a+b for a, b in zip(x, y, strict=True))
                         for x, y in combinations_with_replacement(raw, 2)}
                found = set()
                for heights in product(range(3), repeat=f):
                    try:
                        face.check(2, heights)
                    except ValueError:
                        counts.update(bad_heights=1)
                        continue
                    found.add(affine.totals(2, heights))
                require(pairs == found, "integer height model")
                counts.update(two_draw_faces=1)
    return counts


def rooted(edges, queries):
    """Build the actual exhausted BFS streams and the independent oracle clauses."""
    graph = Graph({x for pair in edges + queries for x in pair}, edges)
    result = offline(graph, queries, plus=True, inverse=False)
    streams = {}
    for side, adj in zip("fr", graph.orient(False), strict=True):
        for root in sorted({q[side == "r"] for q in queries}):
            cells = []
            seen = [root]
            for u in seen:
                previous = None
                for v in (*adj.get(u, ()), None):
                    cells.append((side, u, previous))
                    previous = v
                    if v is not None and v not in seen:
                        seen.append(v)
            streams[side, root] = cells
    return Network(streams, result.one_sided)


def width(net):
    return max(Counter(side for side, _ in net.streams).values())


def boundaries():
    # One canonical cut pays for forward only. A reverse purchase can still tie.
    net = rooted([(0, 1), (2, 3)], [(0, 3)])
    face, _ = solve(net, ((1, 1),), verify)
    inspected = {("f", 0): 3, ("r", 3): 2}
    require(face.lengths(net, 0)["r", 3] == 0, "canonical reverse")
    require(face.pending(net, inspected) == {("r", 3)}, "missed reverse purchase")
    inspected["f", 0] = 2
    require(face.pending(net, inspected) == set(inspected), "missed forward purchase")
    other = rooted([(2, 3)], [(0, 3)])
    forced, _ = solve(other, ((1, 1),), verify)
    require(not forced.pending(other, {("f", 0): 1, ("r", 3): 2}), "impossible purchase")
    expect_failure(lambda: solve(net, ((1, 0),), verify))
    expect_failure(lambda: solve(net, ((1, 2**70),), verify))
    expect_failure(lambda: face.check(1, (2,) * len(face.requires)))
    expect_failure(lambda: Network({("f", 0): [("r", 0)], ("r", 0): [("r", 0)]},
                                   {(0, 0): Certificate.witnesses(1, 1)}), ArithmeticError)

    # A zero marginal payment can hide non-milestone prefixes.
    net = rooted([(0, 1), (1, 2), (3, 4), (4, 5), (5, 6)], [(0, 6), (1, 2)])
    face, affine = solve(net, ((1, 1),), verify)
    require(affine.origin == (5,), "saturated price")
    require({face.lengths(net, m)["f", 1] for m in closed(face)} == {1}, "extra milestone")
    complete = [costs(net.streams, {("f", 0): 5, ("f", 1): n}, (1, 2)) for n in (1, 2, 3)]
    require(complete == [(5, 6), (5, 7), (5, 8)], "saturation example")
    return dict(saturated=complete, hidden_pending=True)


def switches(groups, implications):
    """Rooted all-negative queries with two hubs and fixed endpoints."""
    n = sum(groups)
    fixed = n + 2
    counter = count()
    s = [next(counter) for _ in range(n + fixed + 2)]
    t = [next(counter) for _ in range(n + 2*fixed + 1)]
    a, b = next(counter), next(counter)
    edges = [(v, a) for v in s] + [(b, v) for v in t]
    queries = {(s[i], t[i]) for i in range(n)}
    start = []
    base = 0
    for size in groups:
        start.append(base)
        for j in range(size):
            queries.add((s[base+j], t[base+(j+1)%size]))
        base += size
    for u, v in implications:
        queries.add((s[start[u]], t[start[v]]))
    for i in range(fixed):
        queries.update((s[n+i], t[n+2*i+j]) for j in range(2))
    queries.update((v, t[-1]) for v in s[-2:])
    return rooted(edges, sorted(queries)), fixed


def switch_rows(groups, implications):
    net, fixed = switches(groups, implications)
    r = width(net)
    caps = tuple(range(1, r+1))
    face, affine = solve(net, ((1, 1), (r, 1)), verify)
    total = fixed + sum(groups) + 1
    require(affine.origin == (2*total+2, 3*total) and not basis(affine.steps), "anchor cost")
    rows = {costs(net.streams, face.lengths(net, m), caps) for m in closed(face)}
    possible = {sum(w*q for w, q in zip(groups, picks, strict=True))
                for picks in product((0, 1), repeat=len(groups))
                if all(picks[v] <= picks[u] for u, v in implications)}
    expected = {tuple(2*total + min(k, fixed+m) + min(k, sum(groups)+1-m) for k in caps)
                for m in possible}
    require(rows == expected, "inexact switch model")
    return net, fixed, face, rows


def nonlinear():
    net, fixed, face, rows = switch_rows([2, 3], [])
    caps = tuple(range(1, width(net)+1))
    candidate = _chain(net, face, caps)
    rank = len(basis(subtract(row, candidate.origin) for row in rows))
    step_rank = len(basis(candidate.steps))
    require((len(rows), rank, step_rank) == (4, 3, 2), "zero-price counterexample")
    require(len(face.modular(net, caps)) < len(caps), "missed nonlinear cap")

    graphs = list(combinations(range(4), 2))
    found = 0
    for mask in range(1 << len(graphs)):
        edges = [edge for j, edge in enumerate(graphs) if mask >> j & 1]
        scale = 1 + max(len(edges), 3)
        groups = [scale]*4 + [1]*len(edges)
        implications = [(v, 4+i) for i, pair in enumerate(edges) for v in pair]
        _, fixed, _, vectors = switch_rows(groups, implications)
        t = fixed + 3*scale + 3
        detected = any(2*row[t-1] - row[t-2] - row[t] for row in vectors)
        triangle = any(all(e in edges for e in combinations(triple, 2))
                       for triple in combinations(range(4), 3))
        require(detected == triangle, "clique reduction")
        found += int(detected)
    return dict(all_rank=rank, chain_rank=step_rank, graphs=64, with_triangle=found)


def arithmetic():
    require(Affine((1, 1), ((4, -4), (6, -6))).period((2, 0)) == 2, "nonprimitive steps")
    require(Affine((0, 0), ((2, 1), (1, 2))).period((1, 0)) == 3, "coupled lattice")
    require(Affine((0, 0), ((-3, 3),)).period((Fraction(-3, 5), Fraction(3, 5))) == 5, "fractions")
    require(Affine((3,), ()).period((4,)) is None, "outside affine hull")

    # Build a full-price game with an integral target in the lattice but no pure optimum.
    fresh = count()
    edges, queries = [], []
    for delta in (4, 6):
        size = 2*delta + 1
        left = [next(fresh) for _ in range(size)]
        right = [next(fresh) for _ in range(size)]
        hub = next(fresh)
        edges.extend((v, hub) for v in left)
        edges.extend((next(fresh), v) for v in right[delta//2:])
        queries.extend(product(left, right))
    hub, end = next(fresh), next(fresh)
    for _ in range(12):
        s = next(fresh)
        edges.append((s, hub))
        queries.append((s, end))
    for _ in range(12):
        nxt = next(fresh)
        edges.append((hub, nxt))
        hub = nxt
    for _ in range(162):
        nxt = next(fresh)
        edges.append((nxt, end))
        end = nxt
    net = rooted(edges, queries)
    r = width(net)
    face, affine = solve(net, ((1, 1), (r, 1)), verify)
    caps = tuple(range(1, r+1))
    rows = {costs(net.streams, face.lengths(net, m), caps) for m in closed(face)}
    floors = tuple(24 + 25*min(k, 12) + min(23, 18+k) + min(33, 26+k) for k in caps)
    target = (97, 388)
    require((floors[0], floors[-1]) == (95, 380), "wrong axis optima")
    require({(a[0], a[-1]) for a in rows} == {(105-d, 380+d) for d in (0, 4, 6, 10)}, "switches")
    require(basis(affine.steps) == ((2, -2),) and affine.period(target) == 1, "wrong lattice")
    require(all((a[0], a[-1]) != target for a in rows), "unexpected pure optimum")
    pair = [a for a in rows if a[-1] in (386, 390)]
    worst = max(Fraction(a+b, 2*opt) for a, b, opt in zip(*pair, floors, strict=True))
    require(worst == Fraction(485, 475), "not an optimal two-draw witness")
    return dict(factor=str(worst), lattice_period=1, fewest_draws=2, target=target)


if __name__ == "__main__":
    rng = Random(336)
    report = dict(residual=residual_tests(rng), prices=prices_test(rng), boundaries=boundaries(),
                  nonlinear=nonlinear(), arithmetic=arithmetic(),
                  periods=check_periods(rng, rooted, width, verify),
                  witness=check_witness(rooted, width, verify, closed, costs))
    print(json.dumps(report, sort_keys=True, indent=2))
