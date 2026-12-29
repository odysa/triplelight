"""Offline adversarial checks of the two CLIQUE reductions. Stdlib only."""

from collections import Counter, defaultdict
from itertools import combinations, product
from math import comb, gcd
import json


def require(ok):
    if not ok:
        raise AssertionError


def projection(m, q, n):
    f, l = n + 2, 2*n + 3
    t = f + q
    require(1 < t - 1 and t + 1 < 3*n + 5)
    return tuple(min(k, m+f) + min(k, n+1-m) - l for k in range(t-1, t+2))


def determinant(u, v, w):
    a, b, c = u
    d, e, f = v
    g, h, i = w
    return a*(e*i-f*h) + b*(f*g-d*i) + c*(d*h-e*g)


def fixture(small, t):
    w = sum(small)
    weights = (*small, 4*w, 3*w)
    d, x, y = 8*w, 4*w+t, 4*w-t
    m, base = 2*d + 1, 5*d + 3*len(weights)
    u, e = y*m+d-base, x*m-base
    j = e-u
    require(all(a > 0 and not a % 2 for a in weights))
    require(0 < t < w and not t % 2 and j >= 2 and not j % 2 and u-j >= 8)
    return weights, x, y, m, u, e


def formula_test(small, t):
    # Upper-bound the lottery against separate block floors. The equalities
    # beyond saturation hold on every rooted plan, including extra purchases.
    weights, x, y, m, u, e = fixture(small, t)
    w = sum(small)
    for k in range(1, 8*w + 3):
        floor = u if k == 1 else e
        num = w*floor
        for a, p in zip(weights, [t]*len(small)+[w, 0], strict=True):
            f, r = 4*a + 2 + min(k, 2*a+1), 5*a + 3
            floor += min(f, r)
            num += p*f + (w-p)*r
        gap = (m+1)*w*floor - m*num
        if k == 1 or k >= 8*w + 1:
            require(gap == 0 and floor == (y if k == 1 else x)*m)
        else:
            require(gap > 0)


def all_graphs():
    cases = Counter()
    params = set()
    for v in (4, 5):
        edges = tuple(combinations(range(v), 2))
        for mask in range(1, 1 << len(edges)):
            active = {edge for j, edge in enumerate(edges) if mask >> j & 1}
            for p in range(3, v):
                yes = any(set(combinations(a, 2)) <= active for a in combinations(range(v), p))
                b = 1 + max(len(active), comb(p, 2))
                n, q = b*v + len(active), b*p + comb(p, 2)
                # For each vertex subset, every subset of its internal edges is legal.
                ms = set()
                for select in range(1 << v):
                    count = sum((select >> i & 1) * (select >> j & 1) for i, j in active)
                    ms.update(range(b*select.bit_count(), b*select.bit_count()+count+1))
                require((q in ms) == yes and {0, n-1, n} <= ms and n-q >= 2)
                vectors = {i: projection(i, q, n) for i in ms}
                require(vectors[0] == (0, 0, 0))
                require(all(2*u[1]-u[0]-u[2] == int(i == q) for i, u in vectors.items()))
                a, c = vectors[n], vectors[n-1]
                require(tuple(y-x for x, y in zip(a, c)) == (1, 1, 1))
                require(abs(determinant(a, c, (-1, 0, 0))) == 1)
                if yes:
                    require(vectors[q] == (-1, 0, 0))
                small, t, w = (2*b,)*v + (2,)*len(active), 2*q, 2*n
                params.add((small, t))
                # Endpoint lattice and pure choices with the original large blocks.
                totals = {2*s+offset for s in ms for offset in (0, 3*w, 4*w, 7*w)}
                require(gcd(*totals) == 2 and ((4*w+t in totals) == yes))
                # Half-and-half variant. The new right filler can only follow the left.
                left, right = 3*w - 2*t, 2*w
                goal = (w+left+right)//2
                totals2 = {2*s+offset for s in ms for offset in (0, left, left+right)}
                require((goal in totals2) == yes and 2*goal == max(totals2))
                params.add((small+(left, right), goal))
                cases["graphs_with_target"] += 1
                cases["full_lattice_and_pure_yes" if yes else "plane_and_pure_no"] += 1
    for small, t in params:
        formula_test(small, t)
    cases["distinct_lottery_parameters"] = len(params)
    return cases


class Rooted:
    """Pure oriented components. Connect them by previously unobserved arcs."""

    def __init__(self, shallow=False):
        self.shallow = shallow
        self.forward, self.reverse = [], []
        self.labels = []
        self.arcs = []

    def node(self, role):
        label = len(self.labels)
        self.labels.append(role)
        return label

    def path(self, role, length):
        require(length > 0 and length % 2)
        start = cur = self.node(role)
        (self.forward if role == "f" else self.reverse).append(start)
        for _ in range((length-1)//2):
            nxt = self.node(role)
            self.arcs.append((cur, nxt) if role == "f" else (nxt, cur))
            if not self.shallow:
                cur = nxt
        return start

    def star(self, role, count, shared=1):
        hub = self.path(role, shared)
        roots = [self.node(role) for _ in range(count)]
        self.arcs.extend((u, hub) if role == "f" else (hub, u) for u in roots)
        return roots

    def connect(self):
        if self.shallow:
            h = self.node("bridge")
            self.arcs.extend((r, h) for r in self.reverse)
            self.arcs.extend((h, f) for f in self.forward)
        else:
            self.arcs.extend((r, self.forward[0]) for r in self.reverse)
            self.arcs.extend((self.reverse[0], f) for f in self.forward[1:])
        nbr = defaultdict(set)
        for u, v in self.arcs:
            nbr[u].add(v)
            nbr[v].add(u)
        if self.shallow:
            require(1+len(nbr[h])+sum(len(nbr[z])-1 for z in nbr[h]) == len(self.labels))
        seen = {0}
        stack = [0]
        while stack:
            for v in nbr[stack.pop()]:
                if v not in seen:
                    seen.add(v)
                    stack.append(v)
        require(len(seen) == len(self.arcs)+1 == len(self.labels))

    def streams(self, demands):
        adj = {"f": defaultdict(list), "r": defaultdict(list)}
        for u, v in self.arcs:
            adj["f"][u].append(v)
            adj["r"][v].append(u)
        streams = {}
        for role, roots in zip("fr", zip(*demands), strict=True):
            for root in set(roots):
                require(root not in streams)
                events = []
                queue = [root]
                seen = {root}
                for u in queue:
                    require(self.labels[u] == role)
                    previous = None
                    for v in sorted(adj[role][u]):
                        events.append((role, u, previous))
                        previous = v
                        if v not in seen:
                            seen.add(v)
                            queue.append(v)
                    events.append((role, u, previous))
                require(len(events) == len(set(events)))
                streams[root] = tuple(events)
        return streams

    def check(self, demands):
        require(len(demands) == len(set(demands)))
        old = self.streams(demands)
        self.connect()
        require(self.streams(demands) == old)
        return old


def vector(streams, taken, limit):
    owners = Counter(event for src in taken for event in streams[src])
    counts = Counter(owners.values())
    require(max(counts) <= limit)
    return tuple(sum(min(k, m)*n for m, n in counts.items()) for k in range(1, limit+1))


def connected_first():
    n = 2
    f, l, width = n+2, 2*n+3, 3*n+5
    g = Rooted()
    left = g.star("f", n+f+2)
    right = g.star("r", width)
    qs = list(zip(left[:n], right[:n]))
    qs += [(left[n+i], right[n+2*i+j]) for i in range(f) for j in range(2)]
    qs += [(u, right[-1]) for u in left[-2:]]
    qs.append((left[0], right[1]))
    costs = g.check(qs)
    require(all(len(row) == 3 for row in costs.values()))
    # Exhaust every whole-search cover by choosing all forward purchases first.
    selected = set()
    count = 0
    for bits in product((0, 1), repeat=len(left)):
        take = {x for x, bit in zip(left, bits) if bit}
        need = {v for u, v in qs if u not in take}
        free = set(right)-need
        for rbits in product((0, 1), repeat=len(free)):
            plan = take | need | {x for x, bit in zip(free, rbits) if bit}
            count += 1
            row = vector(costs, plan, width)
            require(len(plan) >= l)
            if len(plan) == l:
                selected.add(bits[:n])
                m = sum(bits[:n])
                require(row == tuple(2*l + min(k,f+m)+min(k,n+1-m) for k in range(1,width+1)))
            else:
                require(row[0]+row[-1] > 5*l+2)
            require(all(a >= 2*l+1+min(k,l-1) for k, a in enumerate(row, 1)))
    require(selected == {(0, 0), (1, 0), (1, 1)})
    return dict(vertices=len(g.labels), whole_covers=count, paid_minimizers=len(selected))


def connected_second(implication, scaled):
    # Weight 2 and 8. A cross demand can be repaired by an extra one-cell reverse.
    small, t = (2, 8), 2
    w = sum(small)
    weights, x, y, m, u, e = fixture(small, t)
    factor = 3 if scaled else 1
    if scaled:
        base = 7*sum(weights)+5*len(weights)
        u, e = 3*(y*m+x+y)-base, 3*x*m-base
    g = Rooted(shallow=scaled)
    blocks, qs = [], []
    for a in weights:
        fwd = g.star("f", 2*a+1, factor)
        long = [(5 if j < a//2+1 else 3) for j in range(2*a+1)]
        old = [(1 if j < a//2 else 3) for j in range(2*a+1)]
        rev = [g.path("r", n) for n in (long if scaled else old)]
        blocks.append((rev, fwd))
        qs.extend(product(fwd, rev))
    i, j = implication
    extra = blocks[i][1][0], blocks[j][0][0]
    qs.append(extra)
    gap = e-u
    force = g.star("f", 2, gap-1) + g.star("f", 2)
    remaining = u-gap-8
    if scaled:
        twos = (2*remaining) % 3
        ones = (remaining-5*twos)//3
        require(ones >= 0 and 3*ones+5*twos == remaining)
        force.extend(g.path("f", length) for length in [3]*ones+[5]*twos)
    else:
        force.extend(g.path("f", 1) for _ in range(remaining))
    guard = g.path("r", 2*((e+1)//2)+1)
    qs.extend((v, guard) for v in force)
    cost = g.check(qs)
    require(bool(min(map(len, cost.values())) > 1) == scaled)
    limit = 8*w + 1
    require(max(Counter(c for row in cost.values() for c in row).values()) == limit)
    require(vector(cost, force, limit) == (u,) + (e,)*(limit-1))
    require(len(cost[guard]) > e)
    # Every feasible cover contains one of these candidates. All further
    # purchases are monotone at every cap, strictly increasing at delivery.
    rows, simple = [], {}
    for flags in product((0, 1), repeat=len(weights)):
        core = {root for idx, f in enumerate(flags) for root in blocks[idx][f]}
        repairs = [set()] if flags[j] <= flags[i] else [{r} for r in extra]
        for add, back in product(repairs, [force, [guard]]):
            take = core | add | set(back)
            require(all(s in take or t in take for s, t in qs))
            c = vector(cost, take, limit)
            rows.append(c)
            if not add and back is force:
                simple[flags] = c
                require(c[0]+c[-1] == factor*(x+y)*(m+1))
            else:
                require(c[0]+c[-1] > factor*(x+y)*(m+1))
    minima = tuple(map(min, zip(*rows)))
    require((minima[0], minima[-1]) == (factor*y*m, factor*x*m))
    target = factor*y*(m+1), factor*x*(m+1)
    require(gcd(*(c[0]-target[0] for c in simple.values())) == 2*factor)
    winners = sum(all(a*m <= (m+1)*b for a, b in zip(c, minima)) for c in simple.values())
    require(winners == int(implication == (0, 1)))
    lo, hi = simple[0, 0, 1, 0], simple[1, 1, 1, 0]
    gaps = [(m+1)*b*w - m*((w-t)*v+t*z) for b,v,z in zip(minima,lo,hi)]
    require(gaps[0] == gaps[-1] == 0 and min(gaps[1:-1]) > 0)
    k = 6
    floor = e + sum(min(4*a + 2 + factor*min(k, 2*a+1),
                        4*a + 2 + factor*(a+1)) for a in weights)
    closed = min(c[k-1] for c in simple.values())
    if implication == (0, 1):
        require(floor < minima[k-1] < closed)
    return dict(nonempty_radius_two=scaled, implication=list(implication), vertices=len(g.labels), demands=len(qs),
                canonical=len(simple), pure_optima=winners, period=1,
                cap6=[floor, minima[k-1], closed], strict_interior=len(gaps)-2)


def endpoint_trap():
    # p=3 on 10 vertices with just one edge. Both bad choices saturate all
    # small blocks. At k=17 independent minima are simultaneously attainable.
    small = (8,)*10+(2,)
    w, t = sum(small), 30
    weights, x, y, m, u, e = fixture(small, t)

    def c(k, flags):
        return (u if k == 1 else e) + sum(
            4*a+2+min(k, 2*a+1) if f else 5*a+3 for a, f in zip(weights, flags))

    def mix(k):
        return t*c(k, [1]*len(small)+[1, 0]) + (w-t)*c(k, [1]*len(small)+[0, 1])

    require(mix(1) == w*y*(m+1) and mix(8*w+1) == w*x*(m+1))
    k = 17
    floor = c(k, [0]*len(small)+[1, 1])
    require(floor == e + sum(min(4*a+2+min(k, 2*a+1), 5*a+3) for a in weights))
    require(m*mix(k) > (m+1)*w*floor and not mix(k) % w)
    return dict(cap=k, optimum=floor, expected=mix(k)//w, factor=[m+1,m])


def draw_extension():
    cases = 0
    for d in range(1, 7):
        for i, j in ((0, 1), (1, 0)):
            small, t, w = (2, 8), 2, 10
            tail = 2*w
            z = tail+w
            goal = (2*d+1)*z
            gate = d*goal-t
            enlarged = gate+z
            # Enumerate all exact sums of j' arbitrary optimal-price choices
            # before imposing the cap bounds, allowing either large block.
            single = {a*gate+b*tail+2*x+8*y
                      for a,b,x,y in product((0, 1), repeat=4)
                      if b <= min(x,y) and max(x,y) <= a and (x,y)[j] <= (x,y)[i]}
            require(gcd(*single) == 2 and max(single) == enlarged)
            options = {s + h*enlarged for s in single for h in (0,3,4,7)}
            sums = {0}
            for draws in range(1, 2*d):
                sums = {a+b for a in sums for b in options}
                require((draws*(4*enlarged+goal) in sums) == (draws == d and i == 0))
                cases += 1
            if d <= 2:
                formula_test((*small, gate, tail), goal)
    return dict(draw_parameters=6, endpoint_sum_checks=cases)


if __name__ == "__main__":
    print(json.dumps(dict(
        labelled=all_graphs(),
        connected_unpaid=connected_first(),
        connected_period=[connected_second(a, scaled)
                          for scaled in (False, True) for a in [(0, 1), (1, 0)]],
        bad_lottery=endpoint_trap(),
        extension=draw_extension(),
    ), sort_keys=True, indent=2))
