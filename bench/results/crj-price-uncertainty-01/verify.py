"""Explicit retained-prefix checks, independent of the benchmark engine and cuts."""

import json
from collections import Counter, defaultdict, deque
from fractions import Fraction as Q
from itertools import combinations, product
from math import isqrt
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from simultaneous import endpoints, exact_lottery

if not __debug__:
    raise RuntimeError("run without -O")


class Stream:
    def __init__(self, adj, role, seed, descending):
        self.events, self.first = [], {}
        seen, queue = {seed}, deque([seed])
        while queue:
            here, prev = queue.popleft(), None
            for nxt in sorted(adj[here], reverse=descending):
                self.events.append(((role, here, prev), nxt))
                self.first.setdefault(nxt, len(self.events))
                if nxt not in seen:
                    queue.append(nxt)
                    seen.add(nxt)
                prev = nxt
            self.events.append(((role, here, prev), None))
        self.cells = [cell for cell, _ in self.events]
        assert len(set(self.cells)) == len(self.cells)

    def cross(self, a, b):
        return next(i for i, ((_, v, _), w) in enumerate(self.events, 1) if (v, w) == (a, b))


def model(edges, demands, inverse=False, descending=False):
    arcs = {(b, a) if inverse else (a, b) for a, b in edges}
    f, r = defaultdict(set), defaultdict(set)
    for s, t in arcs:
        f[s].add(t)
        r[t].add(s)
    sources, targets = (sorted(set(side)) for side in zip(*demands))
    left = {s: Stream(f, 0, s, descending) for s in sources}
    right = {t: Stream(r, 1, t, descending) for t in targets}
    # Independent positive reachability, including nonempty returns to a seed.
    for s in sources:
        reachable = set(f[s])
        while extra := {w for v in reachable for w in f[v]} - reachable:
            reachable.update(extra)
        assert set(left[s].first) == reachable
        assert all((t in reachable) == (s in right[t].first) for t in targets)
    return left, right


def decided(s, t, f, r, i, j, meeting, free):
    if free or i == len(f.cells) or j == len(r.cells):
        return True
    if f.first.get(t, i + 1) <= i or r.first.get(s, j + 1) <= j:
        return True
    return meeting and any(a <= i and r.first.get(v, j + 1) <= j for v, a in f.first.items())


def costs(streams, lengths):
    cells = [c for q, n in zip(streams.values(), lengths, strict=True) for c in q.cells[:n]]
    return len(set(cells)), len(cells)


def exhaustive(edges, demands, inverse, star, meeting):
    """No cut or endpoint assumption. Enumerate every integer prefix vector."""
    left, right = model(edges, demands, inverse)
    streams = [*left.values(), *right.values()]
    spans = [range(len(x.cells) + 1) for x in streams]
    constraints = []
    for s, t in demands:
        f, rev = left[s], right[t]
        a, b = streams.index(f), streams.index(rev)
        free = not edges or (star and s == t)
        matrix = [[decided(s, t, f, rev, i, j, meeting, free) for j in spans[b]] for i in spans[a]]
        constraints.append((a, b, matrix))
    # The j-th layer counts cells with at least j deliveries. Prefix sums of
    # layers give the cost of each extremal charge g_t(m)=min(t,m).
    index, masks = {}, []
    for q in streams:
        row = [0]
        for cell in q.cells:
            row.append(row[-1] | (1 << index.setdefault(cell, len(index))))
        masks.append(row)
    width = max(len(left), len(right))
    vectors = feasible = 0
    profiles = set()
    for lengths in product(*spans):
        vectors += 1
        if not all(m[lengths[a]][lengths[b]] for a, b, m in constraints):
            continue
        feasible += 1
        layers = [0] * width
        for mask, n in zip(masks, lengths):
            carry = mask[n]
            for j in range(width):
                layers[j], carry = layers[j] | carry, layers[j] & carry
                if not carry:
                    break
            assert not carry
        counts = tuple(x.bit_count() for x in layers)
        assert sum(counts) == sum(lengths)
        profiles.add(counts)
    return profiles, vectors, feasible


def frontier(points):
    out = []
    for u, e in sorted(set(points)):
        if not out or e < out[-1][1]:
            out.append((u, e))
    return out


def game(points, width):
    """Check the scalar oracle against every pure point and all diagonal crossings."""
    pts = sorted(set(points))
    u, e = min(x for x, _ in pts), min(y for _, y in pts)
    assert all(x <= y <= width * x for x, y in pts)
    n = max(y for x, y in pts)
    d, v, _ = endpoints(width, u, e)
    assert d * d <= width and (2 * v - 1) ** 2 <= width
    best = Q(1)
    if u:
        xy = [(Q(x, u), Q(y, e)) for x, y in frontier(pts)]
        best = min(max(a, b) for a, b in xy)
        for (a, b), (c, h) in combinations(xy, 2):
            if a < b and c > h:
                q = (c - h) / (c - h + b - a)
                best = min(best, q * a + (1 - q) * c)
        assert best <= v and min(max(a, b) for a, b in xy) <= d
    for sign in (-1, 1):

        def ask(alpha, beta):
            return min(pts, key=lambda p: (alpha * p[0] + beta * p[1], sign * p[0], sign * p[1]))

        out = exact_lottery(ask, n)
        left, right, p, z = out.left, out.right, out.probability_left, out.price
        assert 0 <= p <= 1 and 0 <= z <= 1 and out.calls <= 2 + (n * n).bit_length()
        assert out.ratio == best
        assert (
            p * left[0] + (1 - p) * right[0] == u * best and p * left[1] + (1 - p) * right[1] == e * best
        )
        assert min(z * x + (1 - z) * y for x, y in pts) == best * (z * u + (1 - z) * e)
    return out


def verify_profiles(profiles):
    width = len(next(iter(profiles)))
    pts = {(layers[0], sum(layers)) for layers in profiles}
    u, e = min(x for x, y in pts), min(y for x, y in pts)
    d, v, p = endpoints(width, u, e)
    for t in range(1, width + 1):
        opt = min(sum(row[:t]) for row in profiles)
        assert (width - 1) * opt >= (width - t) * u + (t - 1) * e
        assert p * e + (1 - p) * t * u <= v * opt
        assert (e if e * e <= width * u * u else t * u) <= d * opt
    return game(pts, width)


def negative(r, h, ell):
    source = [f"s{i}" for i in range(r)]
    target = [f"t{i}" for i in range(r)]
    edges = {(s, "h0") for s in source}
    edges.update((f"h{i}", f"h{i + 1}") for i in range(h))
    for t in target:
        chain = [t] + [f"{t}.{j}" for j in range(ell)]
        edges.update(zip(chain[1:], chain))
    return edges, list(product(source, target))


def positive(r, k, m):
    source = [f"s{i}" for i in range(r)]
    target = [f"t{i}" for i in range(r)]
    edges = set(zip("xapq", "apqb"))
    edges.update((s, "x") for s in source)
    edges.update(("x", f"u{i}") for i in range(k))
    for t in target:
        edges.add(("b", t))
        edges.update((f"{t}.{j}", t) for j in range(m))
    undirected = defaultdict(set)
    for x, y in edges:
        undirected[x].add(y)
        undirected[y].add(x)
    reached = set()
    stack = ["x"]
    while stack:
        v = stack.pop()
        if v not in reached:
            reached.add(v)
            stack.extend(undirected[v] - reached)
    assert len(reached) == len(undirected) == len(edges) + 1
    return edges, list(product(source, target))


def barriers(yes, r, h, ell):
    edges, demands = (positive if yes else negative)(r, h, ell)
    f_cost = (2 * h + 2 * r + 5, r * (2 * h + 7)) if yes else (2 * r + 2 * h + 1, r * (2 * h + 3))
    r_cost = (r * (2 * ell + 2) + 3, r * (2 * ell + 5)) if yes else (r * (2 * ell + 1),) * 2
    f_full = (2 * h + 3 * r + 8, r * (2 * h + r + 10)) if yes else f_cost
    r_full = (r * (2 * ell + 3) + 8, r * (2 * ell + r + 10)) if yes else r_cost
    for flip, inverse, descending in product([False, True], repeat=3):
        arcs = {(b, a) for a, b in edges} if flip != inverse else edges
        pairs = [(t, s) for s, t in demands] if flip else demands
        left, right = model(arcs, pairs, inverse, descending)
        assert len(left) == len(right) == r and len(pairs) == r * r
        forward, reverse = (right, left) if flip else (left, right)

        def cuts(streams, x, y):
            return {v: q.cross(x, y) if yes else len(q.cells) for v, q in streams.items()}

        a, b = cuts(forward, "p", "q"), cuts(reverse, "q", "p")
        assert costs(forward, a.values()) == f_cost and costs(reverse, b.values()) == r_cost

        def direct(streams, goals):
            return [max(q.first[t] for t in goals) if yes else len(q.cells) for q in streams.values()]

        assert costs(forward, direct(forward, reverse)) == f_full
        assert costs(reverse, direct(reverse, forward)) == r_full
        if flip:
            a, b = b, a
        for s, t in pairs:
            f, rev = left[s], right[t]
            assert (t in f.first) == yes
            # Failure at the maximal sub-barrier pair rules out every smaller pair.
            assert not decided(s, t, f, rev, a[s] - 1, b[t] - 1, True, False)
            if yes:
                for i, j in [(a[s], b[t] - 1), (a[s] - 1, b[t])]:
                    assert decided(s, t, f, rev, i, j, True, False)
                    assert not decided(s, t, f, rev, i, j, False, False)
            else:
                assert decided(s, t, f, rev, a[s], 0, False, False)
                assert decided(s, t, f, rev, 0, b[t], False, False)
    return f_cost, r_cost, f_full, r_full


def nonlinear_gap():
    """A strict gap between the two price games on one all-negative instance."""
    sources, targets = [f"s{i}" for i in range(4)], [f"t{i}" for i in range(4)]
    arcs = {("w", "v"), ("v", "z")}
    for i, (s, t) in enumerate(zip(sources, targets)):
        hub = f"hub{i // 2}"
        arcs.update([(s, hub), (hub, hub + "x"), (hub + "x", hub + "y"), ("z", t + "x"), (t + "x", t)])
    pairs = list(product(sources, targets))
    left, right = model(arcs, pairs)
    for s, t in pairs:
        f, rev = left[s], right[t]
        assert t not in f.first
        assert not decided(s, t, f, rev, len(f.cells) - 1, len(rev.cells) - 1, True, False)

    def layers(streams):
        loads = Counter(c for q in streams.values() for c in q.cells)
        return tuple(sum(m >= t for m in loads.values()) for t in range(1, 5))

    f, r = layers(left), layers(right)
    assert f == (18, 10, 0, 0) and r == (21, 5, 5, 5)
    assert verify_profiles({f, r}).ratio == 1
    cf, cr = ([sum(row[:t]) for t in range(1, 5)] for row in (f, r))
    # Cap 2 and cap 4 dictate opposite excesses of p/13 and 2(1-p)/7.
    p = Q(26, 33)
    v = max((p * a + (1 - p) * b) / min(a, b) for a, b in zip(cf, cr))
    assert v == 1 + p / 13 == 1 + 2 * (1 - p) / 7 == Q(35, 33)
    return dict(
        forward_caps=cf,
        reverse_caps=cr,
        linear_ratio="1",
        common_concave_ratio=str(v),
        forward_probability=str(p),
    )


def main():
    counts = Counter()

    def test(edges, demands, inv=False, star=False, meeting=False):
        profiles, vectors, feasible = exhaustive(edges, demands, inv, star, meeting)
        verify_profiles(profiles)
        counts.update(instances=1, prefix_vectors=vectors, feasible=feasible)
        return frontier((row[0], sum(row)) for row in profiles)

    pairs = list(product(range(2), repeat=2))
    subsets = [[edge for i, edge in enumerate(pairs) if mask >> i & 1] for mask in range(16)]
    for edges, keys, inv, star, meet in product(
        subsets, subsets[1:], (False, True), (False, True), (False, True)
    ):
        test(edges, keys, inv, star, meet)
    small = dict(counts)
    counts.clear()
    for yes, r, h, ell in product((False, True), (1, 2, 3, 5), (0, 1, 8), (1, 3)):
        barriers(yes, r, h, ell)
        counts["barrier_orders"] += 8
    components = []
    for yes, r, h, ell in [(False, 2, 4, 3), (False, 2, 4, 4), (False, 3, 2, 2), (True, 2, 1, 1)]:
        g, d = (positive if yes else negative)(r, h, ell)
        a, b, *_ = barriers(yes, r, h, ell)
        for meeting in (False, True):
            efficient = test(g, d, meeting=meeting)
            if not yes:
                assert efficient == frontier([a, b])
        if not yes and r == 2:
            components.append(efficient)
    # Disjoint renaming of every vertex separates all cells and all demands.
    hull = frontier((u + x, e + y) for (u, e), (x, y) in product(*components))
    assert hull == [(26, 44), (27, 36), (32, 32)]
    opt = game(hull, 2)
    assert opt.ratio == Q(12, 11) and opt.price == Q(4, 9)
    assert min(max(Q(u, 26), Q(e, 32)) for u, e in hull) == Q(9, 8)
    assert game([hull[0], hull[-1]], 2).ratio == Q(8, 7)
    strict = dict(
        efficient=hull,
        best_pure="9/8",
        endpoint_lottery="8/7",
        optimum=str(opt.ratio),
        left=opt.left,
        right=opt.right,
        left_probability=str(opt.probability_left),
        supporting_price=str(opt.price),
    )
    tested = 0
    for k in range(1, 6):
        for uu in combinations(range(1, 10), k):
            for ee in combinations(range(1, 10), k):
                if uu[-1] <= ee[0]:
                    game(list(zip(uu, ee[::-1])), 9)
                    tested += 1
    assert tested == 511
    lower = []
    for r in [2, 3, 4, 10, 100]:
        m = 10**6
        k = isqrt(r * m * m)
        a = Q(r * (2 * m + 2) + 3, 2 * k + 3 * r + 8)
        b = Q(2 * k + 7, 2 * m + r + 10)
        d = min(a, b)
        v = (a * b - 1) / (a + b - 2)
        assert a > 1 and b > 1 and d * d <= r and (2 * v - 1) ** 2 <= r
        lower.append(dict(r=r, m=m, k=k, pure_lower=str(d), expected_lower=str(v)))
    print(
        json.dumps(
            dict(
                two_vertex=small,
                families=counts,
                antichains=tested,
                strict_example=strict,
                tree_formula_only=lower,
                nonlinear_gap=nonlinear_gap(),
            ),
            indent=2,
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
