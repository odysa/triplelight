"""Standalone exact checks for the support and slot bounds. No graph engine required."""
from collections import Counter
from fractions import Fraction as F
from itertools import accumulate, combinations_with_replacement
import json
from math import ceil, floor, lcm


def tests(s, slots):
    if slots is None:
        return [F(i, s + 1) for i in range(1, s + 1)], [F(1, s)] * s
    d = min(s, slots)
    small, extra = divmod(slots, d)
    weights = [F(small + (i < extra), slots) for i in range(d)]
    h = ceil(F(slots, s))
    n = 1 if h == 1 else s
    return [F(1 + i * (h - 1), slots + h) for i in range(1, n + 1)], weights


def scalar(s, slots, tally):
    cuts, weights = tests(s, slots)
    alpha = 1 + max(weights)
    grid = [p / alpha for p in accumulate(weights)]
    assert len(grid) <= s and sum(weights) == 1
    if slots is not None:
        assert all((w * slots).denominator == 1 for w in weights)
    values = sorted({*cuts, *grid, *(F(i, 8) for i in range(9))})
    values = sorted(set(values + [1 - v for v in values]))
    by_role = []
    for reverse in (False, True):
        sets = [tuple(x >= 1 - t if reverse else x > t for t in grid) for x in values]
        by_role.append(sets)
        assert all(all(a <= b for a, b in zip(row, nxt)) for row, nxt in zip(sets, sets[1:]))
        for x, row in zip(values, sets):
            used = sum(w for w, included in zip(weights, row) if included)
            assert used <= alpha*x
            if x and (not reverse or x == 1):
                assert used < alpha*x
            tally['marginals'] += 1
        # One address with a repeated incidence at every even rank.
        rows = sets + sets[::2]
        counts = [sum(row) for row in zip(*rows)]
        marginals = sorted((sum(w for w, inc in zip(weights, row) if inc) for row in rows),
                           reverse=True)
        for k, top in enumerate(accumulate(marginals), 1):
            assert top == sum(min(k, c)*w for c, w in zip(counts, weights))
            tally['nested_cap_costs'] += 1
    for x, left in zip(values, by_role[0]):
        for y, right in zip(values, by_role[1]):
            if x+y >= 1:
                assert all(a or b for a, b in zip(left, right))
                tally['conflict_clauses'] += 1
                if x+y == 1:
                    assert not any(a and b for a, b in zip(left, right))
                    tally['tight_conflict_draws'] += len(grid)

    def inflation(cumulative):
        return max(max(v/z, (1-v)/(1-z)) for v, z in zip(cumulative, cuts))

    assert inflation([sum(w for w, t in zip(weights, grid) if t < z) for z in cuts]) == alpha
    if slots is None:
        for j in range(s+1):
            retained = [F(i-(j<i), s) for i in range(1, s+1)]
            assert inflation(retained) == alpha
            tally['uniform_laws_missing_one_split'] += 1
    else:
        for rows in combinations_with_replacement(range(slots+1), len(cuts)):
            if len({0, slots, *rows}) <= s+1:
                assert inflation([F(x, slots) for x in rows]) >= alpha
                tally['legal_slot_allocations'] += 1


def groups(cuts, g):
    Q = lcm(*(z.denominator for z in cuts))
    A = Q * (g+1)
    B = 1 + A**3
    result = []
    for i, z in enumerate(cuts):
        a, q = B**i, 1-z
        x, y = Q**2*q*z*a**2, Q**2*(q+g)*(z+g)*a**2
        assert x.denominator == y.denominator == 1
        result.append(((int(x), a/x), (int(y), (1+g/z)*a/y)))
    return result, F(A+A**2, B-1) if len(cuts) > 1 else F(0)


def ideal(spec, k):
    arms = [(min(k, x)*a, min(k, y)*b) for (x, a), (y, b) in spec]
    splits = [sum(f if i < j else r for i, (f, r) in enumerate(arms)) for j in range(len(spec)+1)]
    return arms, splits


def formulas(cuts, g, tally):
    spec, rho = groups(cuts, g)
    caps = {1, 1+sum(y for _, (y, _) in spec)}
    endpoints = {}
    previous = 0
    for i, ((x, a), (y, b)) in enumerate(spec):
        assert previous < x < y
        previous = y
        switch = x*a/b
        assert x < switch < y
        caps.update((x, y, floor(switch), ceil(switch)))
        endpoints[x], endpoints[y] = (i, 0), (i, 1)
    for k in caps:
        arms, splits = ideal(spec, k)
        costs = [min(f, r) for f, r in arms]
        best = min(splits)
        assert sum(costs) == best
        mean = sum((1-z)*f+z*r for z, (f, r) in zip(cuts, arms))
        assert mean <= (1+g)*best
        if k in endpoints:
            i, role = endpoints[k]
            assert mean == (1+g)*best
            assert best-costs[i] <= rho*costs[i]
            mass = cuts[i] if role else 1-cuts[i]
            assert arms[i][role]/costs[i] == 1+g/mass
            tally['tested_endpoints'] += 1
        tally['price_checks'] += 1
    tally['separated_games'] += 1


class EarlyCrossing(Exception):
    """A root saw the central edge before completing its own subtree."""


class Tree:
    def __init__(self):
        self.adj = ([], [])
        self.payload = {}
        self.central = None

    def vertex(self):
        v = len(self.adj[0])
        for side in self.adj:
            side.append([])
        return v

    def edge(self, u, v, side=0):
        self.adj[side][u].append(v)
        self.adj[1-side][v].append(u)

    def merge(self, layer, side):
        while len(layer) > 1:
            nxt = []
            for i in range(0, len(layer)-1, 2):
                top = self.vertex()
                self.edge(layer[i], top, side)
                self.edge(layer[i+1], top, side)
                nxt.append(top)
            layer = nxt + (layer[-1:] if len(layer)%2 else [])
        return layer[0]

    def inspect(self, roots, demands, positive, descending):
        forward, reverse = self.adj
        total = len(forward)
        assert sum(map(len, forward)) == total-1
        assert max(len(f)+len(b) for f,b in zip(forward, reverse)) <= 3
        seen, queue = {0}, [0]
        for u in queue:
            for v in forward[u]+reverse[u]:
                if v not in seen:
                    queue.append(v)
                    seen.add(v)
        assert len(seen) == total

        owners, touched = {}, set()
        reach, before = {}, {}
        payload_sizes = Counter(self.payload.values())
        for i, (root, side, group) in enumerate(roots):
            seen, queue = {root}, [root]
            entered = 0
            for u in queue:
                if u in self.payload:
                    assert self.payload[u] == (side, group)
                    entered += 1
                prev = None
                for v in [*sorted(self.adj[side][u], reverse=descending), None]:
                    cell = (side, u, prev)
                    assert owners.get(cell, 0) & (1 << i) == 0
                    owners[cell] = owners.get(cell, 0) | (1 << i)
                    if v is None:
                        break
                    arc = (v, u) if side else (u, v)
                    if arc == self.central:
                        if entered != payload_sizes[side, group]:
                            raise EarlyCrossing(entered, payload_sizes[side, group])
                        before[root] = seen.copy()
                    assert v not in seen
                    touched.add(arc)
                    seen.add(v)
                    queue.append(v)
                    prev = v
            assert entered == payload_sizes[side, group]
            reach[root] = seen
        assert len(touched) == total-1
        for s, t in demands:
            assert (t in reach[s]) == positive == (s in reach[t])
            if positive:
                assert before[s].isdisjoint(before[t])
            else:
                assert reach[s].isdisjoint(reach[t])
        all_cells = Counter(owners.values())
        payload_cells = Counter(v for (_, u, _), v in owners.items() if u in self.payload)
        return all_cells, payload_cells


def build(spec, W, positive, delayed=True):
    tree = Tree()
    roots, tips = [], []
    largest = 0
    for side in (0, 1):
        branches = []
        for i, group in enumerate([*spec, ((1, 0), (1, 0))]):
            count, coeff = group[side]
            own = [tree.vertex() for _ in range(count)]
            roots.extend((v, side, i) for v in own)
            branch = tree.vertex()
            branches.append(branch)
            tree.edge(tree.merge(own, side), branch, side)
            if coeff:
                size = ceil(W*coeff+F(1,2))
                nodes = [tree.vertex() for _ in range(size)]
                for j, v in enumerate(nodes):
                    tree.edge(nodes[(j-1)//2] if j else branch, v, side)
                    tree.payload[v] = (side, i)
                largest = max(largest, (count-1).bit_length()+size.bit_length()+1)
        tips.append(tree.merge(branches, side))
    if positive:
        for side in (0, 1):
            for _ in range(largest+2 if delayed else 0):
                v = tree.vertex()
                tree.edge(tips[side], v, side)
                tips[side] = v
        tree.central = tuple(tips)
        tree.edge(*tips)
    else:
        s = next(v for v, side, i in roots if not side and i == len(spec))
        t = next(v for v, side, i in roots if side and not i)
        tree.edge(s, t)
    pairs = [(s, t) for s, side, i in roots if not side
             for t, other, j in roots if other and i <= j]
    return tree, roots, pairs


def covers(roots, demands):
    bit = {root: 1 << i for i, (root, _, _) in enumerate(roots)}
    clauses = [bit[u] | bit[v] for u,v in demands]
    for mask in range(1 << len(roots)):
        if all(mask & edge for edge in clauses):
            yield mask


def cost(histogram, mask, k):
    return sum(freq * min(k, (owners & mask).bit_count()) for owners, freq in histogram.items())


def physical(spec, W, positive, single):
    tree, roots, demands = build(spec, W, positive)
    n = len(spec)
    r = max(sum(d == side for _, d, _ in roots) for side in (0,1))
    masks = [sum(1 << h for h, (_, side, i) in enumerate(roots) if (i >= j) == side)
             for j in range(n+1)]
    active = (1 << len(roots))-1
    for h, (_, _, i) in enumerate(roots):
        if i == n:
            active ^= 1 << h
    candidates = set(covers(roots, demands))
    assert set(masks) <= candidates
    report = dict(vertices=len(tree.adj[0]), width=r, requests=len(demands),
                  all_true=positive, selection_covers=len(candidates), scale=W)
    first = None
    for descending in (False, True):
        cells, payload = tree.inspect(roots, demands, positive, descending)
        if first:
            assert first == (cells, payload)
        first = cells, payload
        # Check the forced part of every cover and the full split completions.
        for selected in candidates:
            j = min((i for h, (_, side, i) in enumerate(roots) if not side
                     and not (selected & (1 << h))), default=n)
            assert masks[j] & active & ~selected == 0
        errors = []
        for k in range(1, r+1):
            _, row = ideal(spec, k)
            for j, mask in enumerate(masks):
                paid = F(cost(payload, mask, k), 2*W)
                total = F(cost(cells, mask, k), 2*W)
                assert row[j] <= paid <= total
                errors.append(total-row[j])
        if single:  # n=1, g=1, z=1/2, ideal V=2 and ideal V_1=3
            xi = max(errors) / min(ideal(spec, 1)[1])
            lower = 3 / ((1+xi)*(2+xi))
            assert lower > (F(116,100) if positive else F(144,100))
            report.update(xi=str(xi), certified_lower_bound_V1_over_V=str(lower))
    return report


def counterexample():
    tree = Tree()
    s1,s2,t1,t2,u,v = [tree.vertex() for _ in range(6)]
    tree.edge(s1, u)
    tree.edge(s2, u)
    tree.edge(s2, t2)
    tree.edge(v, t2)
    for _ in range(7):
        nxt = tree.vertex()
        tree.edge(u, nxt)
        u = nxt
    for _ in range(10):
        nxt = tree.vertex()
        tree.edge(v, nxt)
        v = nxt
    tree.edge(v, t1)
    assert len(tree.adj[0]) == 23
    roots = [(s1, 0, 0), (s2, 0, 0), (t1, 1, 0), (t2, 1, 0)]
    demands = [(s1, t1), (s1, t2), (s2, t1)]
    for order in (False, True):
        cells, _ = tree.inspect(roots, demands, False, order)
        sets = list(covers(roots, demands))
        minimal = [a for a in sets if not any(b != a and a & b == b for b in sets)]
        rows = sorted(tuple(cost(cells, m, k) for k in (1,2)) for m in minimal)
        assert rows == [(21,36), (27,28), (40,40)]
    def best(m):
        return min(max(F(21*j+27*(m-j),21*m), F(36*j+28*(m-j),28*m)) for j in range(m+1))
    ratios = [best(m) for m in (2,3,4)]
    assert ratios == [F(8,7), F(25,21), F(8,7)]
    return dict(minimal_covers=rows, ratios_at_2_3_4_slots=list(map(str, ratios)))


def early_crossing(spec):
    tree, roots, pairs = build(spec, 16, True, delayed=False)
    try:
        tree.inspect(roots, pairs, True, False)
    except EarlyCrossing as failure:
        scanned, required = failure.args
        assert scanned < required
        return dict(vertices_scanned_before_crossing=scanned, required=required)
    raise AssertionError('Removing the depth guard should break this test')


def main():
    if not __debug__:
        raise RuntimeError('run with assertions enabled')
    # Two strict inequalities would miss a tight request at this threshold.
    half = F(1,2)
    assert not (half > half or half > 1-half)
    tally = Counter()
    for s in range(1,8):
        for slots in (None, *range(1,9)):
            scalar(s, slots, tally)
            for g in (1,4,32):
                formulas(tests(s, slots)[0], g, tally)
    one, _ = groups([half], 1)
    toy = [((2, half), (1, F(3,4))), ((1, F(1)), (2, F(2)))]
    out = dict(formula_checks=tally, tie_failure_reproduced=True,
               missing_delay_counterexample=early_crossing(one),
               counterexample_23_vertices=counterexample(),
               one_switch_g_1=[physical(one, 8192, p, True) for p in (False, True)],
               two_group_topology_only=[physical(toy, 16, p, False) for p in (False, True)])
    print(json.dumps(out, indent=2, sort_keys=True))


if __name__ == '__main__':
    main()
