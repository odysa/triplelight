"""Positive-distance certificate rectangles for the fixed-ID separation tests."""
from itertools import permutations, product
import json

CLOCKS = ("plain", "projected", 1, 2, 4, 8)


def need(condition, context):
    if not condition:
        raise AssertionError(context)


def swap(pair):
    return pair[1], pair[0]


class Model:
    def __init__(self, edges, tickets):
        self.vertices = set(x for e in edges + tickets for x in e)
        self.adj = [{x: [] for x in self.vertices} for _ in range(2)]
        need(len(set(edges)) == len(edges), "duplicate input arc")
        for x, y in edges:
            self.adj[0][x].append(y)
            self.adj[1][y].append(x)
        for direction in self.adj:
            for row in direction.values():
                row.sort()
        self.core = {x for x in self.vertices
                     if all(any(y != x for y in d[x]) for d in self.adj)}
        self.tickets = tickets
        self.roles = [{e[d] for e in tickets} for d in range(2)]
        self.closure = {s: self.reachable(s) for s in self.roles[0]}

    def reachable(self, s):
        # No positive identity seed.
        frontier = set(self.adj[0][s])
        reached = set()
        while frontier:
            reached.update(frontier)
            frontier = {v for x in frontier for v in self.adj[0][x]} - reached
        return reached

    def reader(self, root, side, clock):
        filtered = clock != "plain"
        period = clock if isinstance(clock, int) else None
        want = {e[1 - side] for e in self.tickets if e[side] == root}
        queue = [root]
        queued = {root}
        first = {}
        paid = credits = 0
        for x in queue:
            for y in self.adj[side][x]:
                if filtered and y not in self.core and y not in self.roles[1 - side]:
                    continue
                eligible = (y in self.core or y in want) and (y != root or y in want)
                eligible &= (y != x or y == root)
                if (not filtered or eligible) and y not in first:
                    paid += 1
                    first[y] = paid
                    if period and len(first) % period == 0:
                        credits = min(3, credits + 1)
                    if y not in queued and (not filtered or y in self.core):
                        queue.append(y)
                        queued.add(y)
                elif credits:
                    credits -= 1
                else:
                    paid += 1
            paid += 1
        return first, paid

    def tapes(self, clock):
        return [{x: self.reader(x, side, clock) for x in self.roles[side]}
                for side in range(2)]

    def solver(self, tapes, mixed):
        certificates = {}
        for s, t in self.tickets:
            f, fe = tapes[0][s]
            r, re = tapes[1][t]
            positive = t in self.closure[s]
            need((t in f) == (s in r) == positive, "first-arrival sign")
            corners = [(f[t], 0), (0, r[s])] if positive else [(fe, 0), (0, re)]
            if mixed:
                for v in f.keys() & r.keys():
                    need(positive, "false interior meeting")
                    corners.append((f[v], r[v]))
            certificates[s, t] = corners

        def solve(order):
            forward, reverse, costs = {}, {}, {}
            for s, t in order:
                x, y = forward.get(s, 0), reverse.get(t, 0)
                delta = min(max(0, a-x, b-y) for a, b in certificates[s, t])
                need(x+delta <= tapes[0][s][1] and y+delta <= tapes[1][t][1], "overrun")
                forward[s], reverse[t] = x+delta, y+delta
                need((s, t) not in costs or delta == 0, "duplicate payment")
                costs.setdefault((s, t), delta)
            return sum(costs.values()), costs

        return solve


def conflict(p, q):
    rank = {e: i for i, e in enumerate(q)}
    for i, x in enumerate(p):
        for y in p[i+1:]:
            if rank[x] < rank[y]:
                continue
            if x[0] == y[0]:
                return x[0], x[1], y[1], False
            if x[1] == y[1]:
                return x[1], x[0], y[0], True
    return None


def construct(triple, h, mixed):
    s, a, b, transpose = triple
    d = (h-1)//2 + int(mixed)
    ids = iter(range(100, 100 + 4*h-4+d))
    z = [next(ids) for _ in range(h-1)]
    lead, gate = next(ids), next(ids)
    chain = [next(ids) for _ in range(d)]
    x = [next(ids) for _ in range(h-5)]
    y = [next(ids) for _ in range(2*h)]
    need(next(ids, None) is None, "fresh ID count")
    edges = [(s, lead), (s, gate), (s, chain[0]), (lead, a)]
    edges.extend((s, v) for v in x)
    edges.extend((gate, v) for v in y)
    edges.extend((v, a) for v in z)
    edges.extend(zip(chain, chain[1:] + [b]))
    for ring in (x+y, z):
        edges.extend(zip(ring, ring[1:] + ring[:1]))
    need(len(edges) == 8*h-8+d, "arc count")
    return ([swap(e) for e in edges] if transpose else edges), lead, chain[0]


def witnesses(triple, h, mixed, p):
    edges, lead, p1 = construct(triple, h, mixed)
    model = Model(edges, p)
    old = set.union(*model.roles)
    need(model.vertices - old <= model.core, "unprotected padding")
    s, a, b, flip = triple
    for clock in CLOCKS:
        tapes = model.tapes(clock)
        f = tapes[int(flip)][s][0]
        lo = tapes[int(not flip)][a][0]
        hi = tapes[int(not flip)][b][0]
        need(f[a] == h and f[p1] == 3 and f[b] > 3*h, "forward thresholds")
        need(lo[lead] == h and lo[s] >= h, "first reverse threshold")
        need(hi[s] == h+2*int(mixed) and hi[p1] == h-2+2*int(mixed), "chain threshold")
        yield model.solver(tapes, mixed)


def separate(p, q, h, cache):
    triple = conflict(p, q)
    s, a, b, tr = triple
    active = {(s, a), (s, b)}
    if tr:
        active = {swap(e) for e in active}
    extra = min(len(p)-2, sum(len({e[i] for e in p}) for i in (0, 1))-3)
    need(h >= 5 and h % 2 and h > extra, "invalid padding length")
    checks = 0
    for mixed in (False, True):
        key = triple, h, mixed
        if key not in cache:
            cache[key] = list(witnesses(triple, h, mixed, p))
        for solve in cache[key]:
            bad, good = solve(p), solve(q)
            for total, costs in (bad, good):
                need(0 <= total-sum(costs[e] for e in active) <= extra, "extra pivots")
            need(bad[0] >= 2*h and good[0] <= h+extra and bad[0] <= 2*good[0], "ratio")
            checks += 1
    return checks


def permutations_test():
    out = dict(orderedComparisons=0, conflicts=0, commuting=0, diagonal=0, commonTarget=0, checks=0)
    for axes in [((0, 1), (2, 3)), ((0, 1), (0, 1)), ((0, 1), (1, 2))]:
        orders = list(permutations(product(*axes)))
        cache = {}
        for p, q in permutations(orders, 2):
            out["orderedComparisons"] += 1
            triple = conflict(p, q)
            if triple is None:
                out["commuting"] += 1
                continue
            s, a, b, tr = triple
            out["conflicts"] += 1
            out["diagonal"] += int(s in (a, b))
            out["commonTarget"] += int(tr)
            for h, base in [(5, 0), (17, 2**64-4)]:
                left, right = [[(x+base, y+base) for x, y in order] for order in (p, q)]
                out["checks"] += separate(left, right, h, cache)
    return out


def dense():
    ids = [0, 1, 2, 2**64-2, 2**64-1]
    all_pairs = list(product(ids, repeat=2))
    count = 0
    for i, a in enumerate(all_pairs):
        b = all_pairs[5*(i//5)+(i+1)%5]
        tail = [x for x in all_pairs if x not in (a, b)]
        count += separate(tail+[a, b], tail+[b, a], 9, {})
    return dict(pivots=25, maxNuisance=7, h=9, checks=count)


def single_geometry():
    count = 0
    for h, s, flip in product((7, 17, 63), range(3), (False, True)):
        p, q = ([(s, 3), (4, 1)] + t for t in ([(s, 0), (s, 1)], [(s, 1), (s, 0)]))
        if flip:
            p, q = [swap(x) for x in p], [swap(x) for x in q]
        model = Model(construct((s, 0, 1, flip), h, False)[0], p)
        for clock, mixed in product(CLOCKS, (False, True)):
            solve = model.solver(model.tapes(clock), mixed)
            need(solve(p)[0] >= 2*h-2*int(mixed) and solve(q)[0] <= h+2, "shared geometry")
            count += 1
    return count


def projection():
    s, a, b, c = 100, 200, 300, 400
    arcs = [(s, a), (s, b)] + [(s, i) for i in range(4)] + [(s, 220+i) for i in range(9)]
    arcs += [(10+i, a) for i in range(4)] + [(20+i, b) for i in range(4)]
    p, q = [(s, c), (s, a), (s, b)], [(s, c), (s, b), (s, a)]
    model = Model(arcs, p)
    obs = {}
    for clock, mixed in product(CLOCKS, (False, True)):
        solve = model.solver(model.tapes(clock), mixed)
        obs[clock] = [solve(p)[0], solve(q)[0]]
        need(obs[clock] == ([10, 6] if clock == "plain" else [2, 2]), "projection counterexample")
    return dict(h=5, raw=obs["plain"], projected=obs["projected"])


def online(n=4):
    first, second, edges = [], [], []
    for i in range(n):
        u, s, t = 3*i, 3*i+1, 3*i+2
        edges += [(u, t), (s, t), (t, u), (t, s)]
        first.append((u, t))
        second.append((s, t))
    model = Model(edges, first+second)
    need(len(model.core) == 3*n, "online gadget protection")
    bounds = [[b, 4*n-2*b, 2*n+2*b] for b in range(n+1)]
    runs = 0
    for clock, mixed in product(CLOCKS, (False, True)):
        solve = model.solver(model.tapes(clock), mixed)
        lo, hi = [5*n]*(n+1), [0]*(n+1)
        for states in product(range(3), repeat=n):
            pending = n-states.count(2)
            for good in (False, True):
                a, b = (second, first) if good else (first, second)
                order = [a[i] for i, v in enumerate(states) if v == 2]
                for i, v in enumerate(states):
                    order += [[a[i], b[i]], [b[i], a[i]], [b[i]]][v]
                cost = 2*solve(order)[0]
                for j in range(pending, n+1):
                    if good:
                        hi[j] = max(hi[j], cost)
                    else:
                        lo[j] = min(lo[j], cost)
                runs += 1
        need(all(lo[i] == x and hi[i] == y for i, x, y in bounds), "midpoint extrema")
    return dict(gadgets=n, runs=runs, columns=["B", "minBadWork", "maxGoodWork"], bounds=bounds)


def small_domain():
    tickets = list(product(range(2), repeat=2))
    orders = list(permutations(tickets))
    commuting = [(i, j) for i, j in permutations(range(24), 2)
                 if not conflict(orders[i], orders[j])]
    bad = [(i, j) for i, j in permutations(range(24), 2)
           if i < j and conflict(orders[i], orders[j])]
    p = [(0, 1), (0, 0), (1, 0)]
    q = p[::-1]
    need(conflict(p, q), "missing fixed conflict")
    checks = fixed = 0
    summary = []
    for mixed in (False, True):
        tables = []
        for mask in range(16):
            edges = [e for i, e in enumerate(tickets) if mask & (1 << i)]
            tiny = Model(edges, p)
            solve = tiny.solver(tiny.tapes("plain"), mixed)
            need(solve(p)[0] == solve(q)[0], "finite counterexample")
            fixed += 1
            model = Model(edges, tickets)
            for clock in CLOCKS:
                solve = model.solver(model.tapes(clock), mixed)
                normal = [solve(order) for order in orders]
                doubled = [solve(order+order) for order in orders]
                if clock == "plain":
                    tables.append([r[0] for r in normal])
                for i, j in commuting:
                    need(normal[i] == doubled[j], "commutation or duplicate replay")
                    checks += 1
        ties = sum(all(v[i] == v[j] for v in tables) for i, j in bad)
        below = sum(all(max(v[i], v[j]) < 2*min(v[i], v[j]) for v in tables) for i, j in bad)
        summary.append(dict(mixed=mixed, ties=ties, belowTwo=below))
    return checks, fixed, summary


def main():
    checks, fixed, summary = small_domain()
    result = dict(sameGraphChecks=single_geometry(), fixedCounterexample=fixed,
                  projection=projection(), separation=permutations_test(), dense=dense(),
                  online=online(), commuting=checks, fixedDomain=summary)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
